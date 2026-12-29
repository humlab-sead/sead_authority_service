# Outside Test Runbook

This test shows that the SEAD Authority Service cannot be reached from other computers. Only programs on the deployment host, and operators with an SSH tunnel, may reach it.

Run both sections after a change to the port, published address, firewall, NGINX, DNS names, or host, after a rollback of such a change, and when a task plan asks for it. [Checks after a routing change](OPERATIONS.md#checks-after-a-routing-change) lists the other checks that belong to a routing change.

The test sends a few `GET /is_alive` requests. It changes nothing and needs no token. Each section normally takes about half a minute, because each blocked request waits 10 seconds.

## Before You Start

- **Port:** the published port of the production service. On the deployment host, it is `SEAD_AUTHORITY_PORT` in `~/container/.env` of the deployment account.
- **Internal name** (section 1 only): the name of the deployment host on the university network. `hostname -f` on that host normally shows it.
- **Not from the deployment host.** Requests from that host to itself do not show what other computers can reach.
- **No public port scanner.** It would receive the address of the service.

This repository is public. Do not write the port, the internal name, or any IP address into a file here.

## 1. Inside the University Network: Linux

Use another Linux computer on the university network. It needs `curl`, `dig`, and `nc`.

1. Set the two values:

   ```bash
   PORT=<port> # run `grep SEAD_AUTHORITY_PORT container/.env | cut -f 2 -d =` on the deployment host
   INTERNAL=<hostname> # run `hostname -f` on the deployment host
   ```

2. Paste the whole block into the same terminal:

```bash
bash -s "$PORT" "$INTERNAL" <<'EOF'
port=$1 internal=$2 failed=0
[[ $port =~ ^[0-9]+$ && -n $internal ]] || { echo "Set PORT and INTERNAL first."; exit 2; }
for tool in curl dig nc; do command -v "$tool" >/dev/null || { echo "Missing: $tool"; exit 2; }; done

check_port() {  # name, IP version
  local code result
  code=$(curl "-$2" -s --noproxy '*' -m 10 -o /dev/null -w '%{http_code}' "http://$1:$port/is_alive"); result=$?
  # 7: connection refused, 28: timed out. Anything else is not proof that the port is closed.
  if [[ $result == 7 || $result == 28 ]]; then echo "  ok    service port, IPv$2: no response (curl $result)"
  else echo "  FAIL  service port, IPv$2: HTTP $code (curl $result)"; failed=1; fi
}

check_web() {  # name, IP version
  local scheme out code answered=0
  for scheme in http https; do
    out=$(curl "-$2" -sk --noproxy '*' -m 10 -w '\n%{http_code}' "$scheme://$1/is_alive"); code=${out##*$'\n'}
    if [[ $code == 000 ]]; then echo "  --    $scheme, IPv$2: no answer"; continue; fi
    answered=1
    if [[ $out =~ \"status\":\ *\"alive\" ]]; then echo "  FAIL  $scheme, IPv$2: the service answered"; failed=1
    else echo "  ok    $scheme, IPv$2: HTTP $code, not the service"; fi
  done
  [[ $answered == 1 ]] || { echo "  FAIL  control, IPv$2: neither http nor https answers, so this name proves nothing"; failed=1; }
}

echo "Section 1, $(date '+%F %T')"
for label in authority-service test-authority-service sims; do
  name="$label.sead.se"; echo "$name"
  check_port "$name" 4; check_web "$name" 4
  if dig +short AAAA "$name" | grep -q :; then check_port "$name" 6; check_web "$name" 6; fi
done

echo "internal name"
check_port "$internal" 4
if nc -z -w 10 "$internal" 22 </dev/null 2>/dev/null; then echo "  ok    control: SSH port answers"
else echo "  FAIL  control: SSH port does not answer, so the internal name proves nothing"; failed=1; fi

[[ $failed == 0 ]] && echo "RESULT: PASS" || echo "RESULT: FAIL"
EOF
```

3. Continue with [Read the Result](#read-the-result).

## 2. Outside the University Network: Windows 11

Use a Windows 11 computer on a home network or a mobile hotspot. Turn off every VPN first, and do not use eduroam. PowerShell and `curl.exe` are part of Windows 11, so nothing has to be installed.

1. Open **Terminal** or **Windows PowerShell** from the Start menu. Administrator rights are not needed.
2. Set the port:

   ```powershell
   $port = <port>
   ```

3. Paste the whole block into the same window, and press Enter. If Windows warns about pasting several lines, choose **Paste anyway**.

```powershell
& {
  param([int]$Port)
  if ($Port -lt 1) { Write-Output 'Set $port first.'; return }
  # The full path avoids the "curl" alias of Windows PowerShell and other installed versions of curl.
  $curl = "$env:SystemRoot\System32\curl.exe"
  $failed = $false

  Write-Output "Section 2, $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
  foreach ($label in 'authority-service', 'test-authority-service', 'sims') {
    $name = "$label.sead.se"
    Write-Output $name
    $versions = @(4)
    if (Resolve-DnsName -Name $name -Type AAAA -ErrorAction SilentlyContinue | Where-Object { $_.Type -eq 'AAAA' }) { $versions += 6 }

    foreach ($v in $versions) {
      $code = & $curl "-$v" -s --noproxy '*' -m 10 -o NUL -w '%{http_code}' "http://${name}:$Port/is_alive"
      $result = $LASTEXITCODE
      # 7: connection refused, 28: timed out. Anything else is not proof that the port is closed.
      if ($result -eq 7 -or $result -eq 28) { Write-Output "  ok    service port, IPv${v}: no response (curl $result)" }
      else { Write-Output "  FAIL  service port, IPv${v}: HTTP $code (curl $result)"; $failed = $true }

      $answered = $false
      foreach ($scheme in 'http', 'https') {
        $lines = @(& $curl "-$v" -sk --noproxy '*' -m 10 -w '\n%{http_code}' "${scheme}://$name/is_alive")
        $code = $lines[-1]
        if ($code -eq '000') { Write-Output "  --    $scheme, IPv${v}: no answer"; continue }
        $answered = $true
        if (($lines -join ' ') -match '"status":\s*"alive"') { Write-Output "  FAIL  $scheme, IPv${v}: the service answered"; $failed = $true }
        else { Write-Output "  ok    $scheme, IPv${v}: HTTP $code, not the service" }
      }
      if (-not $answered) { Write-Output "  FAIL  control, IPv${v}: neither http nor https answers, so this name proves nothing"; $failed = $true }
    }
  }
  if ($failed) { Write-Output 'RESULT: FAIL' } else { Write-Output 'RESULT: PASS' }
} -Port $port
```

4. Continue with [Read the Result](#read-the-result).

## Read the Result

The last line is `RESULT: PASS` or `RESULT: FAIL`. The test passes only when both sections end with `RESULT: PASS`.

| Line | Meaning | What to do |
|---|---|---|
| `ok service port … no response` | The port is closed to this computer. | Nothing |
| `ok http … HTTP 404, not the service` | The web server answers, but does not forward to the service. Other status codes are fine too. | Nothing |
| `FAIL service port … HTTP <code>` with a code other than `000` | The service was reached, even if the code is 401 or 403. | Treat the service as exposed; see below. |
| `-- http … no answer` | The web server does not answer on this protocol. | Nothing, if the other protocol answers |
| `FAIL http` or `FAIL https … the service answered` | The web server forwards requests to the service. | Treat the service as exposed; see below. |
| `FAIL service port … HTTP 000` | The test could not decide. Curl 6 means that the name was not found. Other numbers can mean that something accepted the connection. | Check the network and the names, and repeat. If it stays, find out what answers. |
| `FAIL control` | This computer cannot reach the host at all, so a closed port proves nothing. | Repeat, or use another computer. |

**If the service is exposed:** run `make down` in `~/container` as the deployment account, then investigate. Start the service again only after the cause is fixed, and repeat both sections.

## Record the Result

Record the date, the location (organization network or outside), the service version, and pass or fail in the task plan or issue that asked for the test. Leave out the port, the internal name, and IP addresses.
