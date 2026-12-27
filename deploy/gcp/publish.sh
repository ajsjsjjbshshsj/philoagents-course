#!/usr/bin/env bash
set -euo pipefail
umask 077
rid="$GITHUB_SHA-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
[[ $rid =~ ^[a-f0-9]{40}-[0-9]+-[0-9]+$ ]]
[[ $VM_IP =~ ^[0-9.]+$ && $VM_USER =~ ^[a-zA-Z_][a-zA-Z0-9_-]*$ ]]
[[ $HOST_KEY =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+$ ]]
[[ $GAME_DOMAIN =~ ^[a-zA-Z0-9.-]+$ ]]
[[ $ENABLED == true || $ENABLED == false ]]
(cd package && sha256sum -c SHA256SUMS)
key="$RUNNER_TEMP/deploy-$rid"
printf '%s %s\n' "$VM_IP" "$HOST_KEY" > "$key.host"
ssh-keygen -q -t ed25519 -N '' -f "$key"
opts=(-o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes
      -o "UserKnownHostsFile=$key.host" -o ConnectTimeout=15 -o ServerAliveInterval=15 -i "$key")
dest="$VM_USER@$VM_IP"
remote=
cleanup() {
  if [[ $remote =~ ^/tmp/philo\.[A-Za-z0-9]+$ ]]; then
    ssh "${opts[@]}" "$dest" "rm -f -- $remote/{api.tar.gz,site.tar.gz,Caddyfile,compose.yaml,release.py,SHA256SUMS}; rmdir $remote" || echo "::warning::Staging cleanup incomplete"
  fi
  gcloud compute os-login ssh-keys remove --key-file="$key.pub" --quiet >/dev/null || echo "::warning::Temporary key expires automatically"
  rm -f -- "$key" "$key.pub" "$key.host"
}
trap cleanup EXIT
gcloud compute os-login ssh-keys add --key-file="$key.pub" --ttl=25m --quiet >/dev/null
for delay in 1 3 6 10; do
  if remote=$(ssh "${opts[@]}" "$dest" 'sudo -n true && mktemp -d /tmp/philo.XXXXXXXX'); then break; fi
  sleep "$delay"
done
[[ $remote =~ ^/tmp/philo\.[A-Za-z0-9]+$ ]]
scp "${opts[@]}" package/{api.tar.gz,site.tar.gz,Caddyfile,compose.yaml,release.py,SHA256SUMS} "$dest:$remote/"
extra=
if [[ $ENABLED == true ]]; then extra=--analytics; fi
ssh "${opts[@]}" "$dest" "cd $remote && sha256sum -c SHA256SUMS && sudo -n systemd-run --wait --collect --unit=philo-$rid /usr/bin/python3 $remote/release.py $rid $GAME_DOMAIN $extra"
curl -fsSL --max-time 20 "https://$GAME_DOMAIN/3d.html" -o /dev/null
curl -fsS --max-time 20 "https://$GAME_DOMAIN/health"
