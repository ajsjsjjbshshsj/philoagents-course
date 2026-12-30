// One real daily answer and one complete debate per speaker, only on a local live preview.
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const port = Number(process.env.PHASE2_LIVE_PORT);
assert(process.env.ROSTER_LIVE === '1' && Number.isInteger(port) && port > 1024 && port < 65536);
const origin = 'http://127.0.0.1:' + port;
const turns = [
  '我认为人可以退出无意义的加班竞赛，省下时间陪伴家人。',
  '朋友提前完成了任务，同事都交接好了，他准时下班去教女儿骑车，没留下来装忙。',
  '若同事确实需要他救急，他应该先帮忙。若只是怕落后被裁，他有积蓄和新的工作机会，愿意为陪女儿承担这个风险。',
  '在完成约定、没有转嫁负担、能承担失去收入的风险时，我才支持他退出竞争。遇到急事就留下来。',
];
async function post(path, body, token) {
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers.Authorization = 'Bearer ' + token;
  const res = await fetch(origin + path, {
    method: 'POST', body: JSON.stringify(body), headers, redirect: 'error', signal: AbortSignal.timeout(120000),
  });
  assert(res.ok, path + ' HTTP ' + res.status);
  return res.json();
}

async function run() {
  const { dailyDilemma, dailyGuests, openingDraft } = await import('../../philoagents-ui/src/three3d/dilemmas.js');
  const topic = Array.from({length: 14}, (_, i) => dailyDilemma(i * 86400000)).find(t => t.title === '三倍薪水');
  const roster = dailyGuests(topic).map(([id]) => id);
  assert.equal(new Set(roster).size, 12);
  const health = await (await fetch(origin + '/health', {redirect: 'error'})).json();
  assert(health.provider === 'local' && health.retrieval === 'ready' && health.speakers === 12);
  const selected = process.argv.slice(2);
  const replies = new Set();
  for (const id of selected.length ? selected : roster) {
    assert(roster.includes(id));
    const {token, player_id} = await post('/session', {player_id: randomUUID()});
    let previous = null;
    const questions = [openingDraft(topic, 1, id) + '我怕自己最后会习惯。', ...turns];
    for (const [round, message] of questions.entries()) {
      const request_id = randomUUID();
      const start = Date.now();
      const data = await post('/chat', {player_id, philosopher_id: id, message, request_id,
        ...(round ? {debate: {previous}} : {})}, token);
      assert.equal(data.kind, 'saved', id + ' ' + round + ' ' + data.kind + ' ' + (data.reason || ''));
      const line = data.response.trim();
      console.log(id, round, Date.now() - start, data.debate?.verdict || '-', line);
      assert(line && !/[<>]|【对[对白话活面]+】|reasoning_content|作为一个AI|假如没人给你打分/.test(line));
      assert(!replies.has(line), 'Duplicate reply');
      replies.add(line);
      assert(['calm','questioning','laughing','serious','thinking','surprised'].includes(data.emotion));
      if (round) {
        assert.equal(data.debate.round, round);
        assert.equal(data.debate.previous, previous);
        previous = request_id;
      }
      if (round === 2) assert.equal(line.match(/[？?]/g)?.length, 1);
      if (round === 4) {
        assert(['draw','persuaded','challenge'].includes(data.debate.verdict));
        for (const quote of Object.values(data.debate.evidence)) assert(turns.some(t => t.startsWith(quote.replace(/…$/, ''))));
      }
    }
  }
  console.log('Checked', replies.size, 'distinct responses. Review speaker voice and argument relevance manually.');
}
run().catch(error => { console.error(error.message); process.exitCode = 1; });
