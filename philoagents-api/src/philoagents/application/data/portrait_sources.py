"""Fetch explicitly selected public HTML and PDF sources and split them with provenance."""

import hashlib
import json
import re
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

USER_AGENT = "PhiloAgentsResearch/1.0"
MAX_BYTES = 4_000_000
INDEX = "https://plato.stanford.edu/contents.html"
HOSTS = {
    "www.dhspriory.org",
    "plato.stanford.edu",
    "www.whipplelib.hps.cam.ac.uk",
    "www.ias.edu",
    "www.stlouisfed.org",
    "www.imf.org",
    "classics.mit.edu",
    "www.marxists.org",
    "www.gutenberg.org",
    "www.economicsnetwork.ac.uk",
    "tsd.naomiklein.org",
    "people.csail.mit.edu",
    "www.newtonproject.ox.ac.uk",
    "courses.csail.mit.edu",
    "www.cs.virginia.edu",
    "ics.uci.edu",
    "cs.uwaterloo.ca",
    "www.vorticity.de",
    "mcnp.lanl.gov",
    "www.dna.caltech.edu",
    "www.mit.edu",
    "competitionandappropriation.econ.ucla.edu",
    "sseh.uchicago.edu",
    "hsnamkoong.github.io",
}


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as tmp:
        json.dump(value, tmp, ensure_ascii=False, indent=2)
        tmp.write("\n")
    Path(tmp.name).replace(path)


def validate_url(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in HOSTS or parts.fragment:
        raise ValueError(f"Expected an approved HTTPS article without fragment: {url}")
    return parts


class ArticleClient:
    def __init__(self, client, cache: Path, refresh=False):
        self.client = client
        self.cache = cache
        self.refresh = refresh
        self.robots = {}
        self.last_request = {}

    def _read(self, url, *, robots=False, pdf=False):
        with self.client.stream(
            "GET", url, headers={"User-Agent": USER_AGENT}, follow_redirects=False
        ) as response:
            if robots and response.status_code == 404:
                return ""
            response.raise_for_status()
            mime = "application/pdf" if pdf else "text/html"
            if (
                not robots
                and mime not in response.headers.get("content-type", "").lower()
            ):
                raise ValueError(f"Expected {mime}: {url}")
            content = bytearray()
            for part in response.iter_bytes(chunk_size=65536):
                content.extend(part)
                if len(content) > (16_000_000 if pdf else MAX_BYTES):
                    raise ValueError(f"Document exceeds size limit: {url}")
            if pdf:
                if not content.startswith(b"%PDF-"):
                    raise ValueError(f"Invalid PDF: {url}")
                return bytes(content)
            return content.decode(response.encoding or "utf-8", errors="replace")

    def fetch(self, url):
        host = validate_url(url).netloc
        pdf = urlsplit(url).path.lower().endswith(".pdf")
        ext = "pdf" if pdf else "html"
        path = self.cache / ext / (digest(url) + "." + ext)
        if path.exists() and not self.refresh:
            return path.read_bytes() if pdf else path.read_text(encoding="utf-8")
        if host not in self.robots:
            rules = RobotFileParser()
            lines = self._read(f"https://{host}/robots.txt", robots=True).splitlines()
            rules.parse(lines)
            # Some sites publish the delay above the first user-agent group.
            delays = [
                float(match.group(1))
                for line in lines
                if (match := re.match(r"(?i)^\s*crawl-delay:\s*(\d+(?:\.\d+)?)", line))
            ]
            self.robots[host] = (
                rules,
                max([2, rules.crawl_delay(USER_AGENT) or 0, *delays]),
            )
            self.last_request[host] = time.monotonic()
        rules, delay = self.robots[host]
        if not rules.can_fetch(USER_AGENT, url):
            raise ValueError(f"Source disallows crawling: {url}")
        time.sleep(max(0, self.last_request[host] + delay - time.monotonic()))
        try:
            data = self._read(url, pdf=pdf)
        finally:
            self.last_request[host] = time.monotonic()
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("wb", dir=path.parent, delete=False) as tmp:
            tmp.write(data if pdf else data.encode("utf-8"))
        Path(tmp.name).replace(path)
        return data


def discover(html, name):
    """Suggest matching SEP entries only. Never follow links from arbitrary articles."""
    words = re.findall(r"[a-z]+", name.lower())
    if not words:
        raise ValueError("Use an English name or topic")
    soup = BeautifulSoup(html, "html.parser")
    result = {}
    for link in soup.select("a[href]"):
        url = urljoin(INDEX, link["href"])
        if not re.fullmatch(r"https://plato\.stanford\.edu/entries/[\w-]+/", url):
            continue
        title = link.get_text(" ", strip=True)
        tokens = re.findall(r"[a-z]+", title.lower())
        if all(w in tokens for w in words):
            result[url] = title
    return result


def chunks(html: str, url: str, limit=2200):
    if urlsplit(url).netloc == "www.marxists.org":
        # The archive omits end tags. html.parser otherwise nests entire chapters.
        html = re.sub(r"(?i)(?=<(?:p|h[234])\b)", "</p>", html)
    soup = BeautifulSoup(html, "html.parser")
    for item in soup.select(
        "script,style,nav,aside,footer,form,#toc,#bibliography,"
        "#related-entries,#academic-tools,#other-internet-resources,.references"
    ):
        item.decompose()
    if urlsplit(url).netloc == "classics.mit.edu":
        # MIT's Internet Classics Archive uses anchors and line breaks, no paragraphs.
        start = soup.select_one('blockquote a[name="start"]')
        if start is None:
            raise ValueError(f"Missing text boundary: {url}")
        body = []
        dialogue = start.find_parent("blockquote").find_next_sibling("blockquote")
        for node in dialogue.children if dialogue else start.next_siblings:
            if node.name in {"hr", "table", "div"}:
                break
            body.append(node.get_text(" ", strip=True))
        root = soup.new_tag("article")
        paragraph = soup.new_tag("p")
        paragraph.string = " ".join(body)
        root.append(paragraph)
    else:
        root = soup.select_one("#article, article, main, [role=main]") or soup.body
    if not root:
        raise ValueError(f"Missing article body: {url}")
    title = root.find("h1") or soup.title
    heading = title.get_text(" ", strip=True) if title else url
    section = heading
    parts = []
    seen = set()
    for tag in root.find_all(["h2", "h3", "h4", "p"]):
        text = " ".join(tag.get_text(" ", strip=True).split())
        if tag.name != "p":
            section = text
            continue
        if len(text) < 45 or text in seen:
            continue
        seen.add(text)
        while text:
            end = len(text)
            if end > limit:
                end = max(
                    text.rfind(delim, 0, limit) + 1
                    for delim in (". ", "。", "！", "？")
                )
                if end < limit // 2:
                    end = text.rfind(" ", 0, limit)
                if end <= 0:
                    end = limit
            piece = text[:end].strip()
            text = text[end:].lstrip()
            if (
                parts
                and parts[-1]["section"] == section
                and len(parts[-1]["body"]) + 1 + len(piece) <= limit
            ):
                parts[-1]["body"] += "\n" + piece
            else:
                parts.append(
                    dict(source=url, title=heading, section=section, body=piece)
                )
    if not parts:
        raise ValueError(f"No usable article paragraphs: {url}")
    for part in parts:
        part["id"] = digest(url + "\n" + part["body"])
    return parts
