# Wisecow on Kubernetes

My solution for the AccuKnox QA Trainee practical assessment.

[Wisecow](https://github.com/nyrahul/wisecow) is a very small web server written in Bash. Every visit shows a cow with a random quote:

```
 ____________________________________
/ You are confused; but this is your \
\ normal state.                      /
 ------------------------------------
        \   ^__^
         \  (oo)\_______
            (__)\       )\/\
                ||----w |
                ||     ||
```

I did not change the app. I put it in a Docker image, run it on Kubernetes over HTTPS, and GitHub Actions tests, builds, pushes and deploys every commit. I also tested the app itself and wrote down the [bugs I found](#bugs-i-found-in-wisecow). All 64 test cases, with steps and results, are in [this Google Sheet](https://docs.google.com/spreadsheets/d/1Q1SQDGikx9tXdKTPmKLq_1OpyTqQOPZiWMNKwGwd09g/edit?usp=sharing).

## What is where

| File | What it does |
|---|---|
| `wisecow.sh`, `LICENSE` | The original app, unchanged (commit `32b220c`, Apache 2.0) |
| `Dockerfile` | Builds the image |
| `k8s/` | The Kubernetes files |
| `scripts/start-cluster.sh` | Starts a small Kubernetes cluster (k3s) inside one Docker container |
| `scripts/deploy.sh` | Makes the certificate and puts Wisecow on the cluster |
| `.github/workflows/ci-cd.yml` | Tests, builds, pushes and deploys every commit |
| `problem2/` | The health checker and the log analyzer, with their tests |

## Run it on your computer

You need Docker, kubectl, openssl and Bash. On Windows, Git Bash has the last two. Nothing else gets installed.

```bash
scripts/start-cluster.sh
export KUBECONFIG=kubeconfig.yaml
scripts/deploy.sh ghcr.io/maximus16042002-cmyk/wisecow:latest
```

After a few seconds, open <https://localhost:8443>. The browser shows a warning first, because the certificate is self-signed. curl can check the certificate without a warning:

```bash
curl --cacert wisecow.crt https://localhost:8443
```

The published image is for Intel and AMD computers. To use your own build instead, for example on a Mac with an Apple chip:

```bash
docker build -t wisecow:local .
docker save wisecow:local | docker exec -i wisecow-k3s ctr images import -
scripts/deploy.sh wisecow:local
```

To remove everything again: `docker rm -f -v wisecow-k3s`

## How a request gets to the cow

```
browser  --HTTPS-->  Traefik (ingress)  -->  service  -->  pod 1 or pod 2  -->  wisecow.sh
```

| File in `k8s/` | Why it is there |
|---|---|
| `namespace.yaml` | A separate area for Wisecow. Kubernetes refuses pods in it that run as root |
| `deployment.yaml` | Keeps two pods running and replaces them one by one during an update |
| `service.yaml` | One fixed address for both pods |
| `ingress.yaml` | The door from outside, HTTPS only |
| `retry.yaml` | Tries a request again when a pod was busy |
| `network-policy.yaml` | Only Traefik may connect to the pods |

The ingress and the retry are made for Traefik, which comes with k3s. Another cluster needs its own version of these two files.

## What happens on every commit

1. **Test:** the tests of the two Python scripts run.
2. **Build:** the image is built, tried out and pushed to `ghcr.io`, tagged with the commit.
3. **Deploy:** exactly this image is deployed to Kubernetes and checked over HTTPS.

If one step fails, the next one does not start.

There is no permanent server behind this. Step 3 starts a fresh cluster on GitHub's machine, and it is gone when the job ends. For a real cluster, the job would need the login of that cluster as a GitHub secret.

## Security

- The app runs as a normal user, with a read-only disk and no extra rights.
- Only HTTPS is served, with TLS 1.2 or 1.3.
- The private key is made during the deployment and stored as a Kubernetes secret. It is never in Git.
- Other pods in the cluster cannot reach Wisecow, and Wisecow cannot connect to the outside.

## Bugs I found in Wisecow

| Bug | What I saw | What I did |
|---|---|---|
| It serves one visitor at a time | 20 requests at the same moment, five times: only 39 of 100 worked | The retry in `retry.yaml`: 100 of 100 worked |
| One silent connection blocks it | Nobody else gets an answer until that visitor leaves | From outside, Traefik waits for a full request first. Inside, the network policy blocks other pods. If it still happens, Kubernetes restarts the pod after about half a minute |
| A `*` in the address lands in the log as file names | `/etc/pass*` was logged as `/etc/passwd /etc/passwd-` | Reported only |
| Every address and method answers 200 | A page that does not exist should give 404 | Reported only |
| No Content-Type header | The browser has to guess that it is HTML | Reported only |
| Quotes are changed | Line breaks get lost. In one quote, `*` turns into the word "response" | Reported only. `fortune \| cowsay -n` would fix it |

## Problem 2: two Python scripts

Both need only Python 3, nothing to install.

**Application health checker.** Up means the page answers with a 2xx status code, everything else is down.

```
$ python problem2/health_checker.py https://github.com --count 3 --interval 2
2026-12-29 00:52:53  UP    https://github.com  HTTP 200  (154 ms)
2026-12-29 00:52:55  UP    https://github.com  HTTP 200  (152 ms)
2026-12-29 00:52:57  UP    https://github.com  HTTP 200  (158 ms)
3 checks: 3 up, 0 down, uptime 100.0%
```

**Log file analyzer.** Works with the default access log of Apache and Nginx.

```
$ python problem2/log_analyzer.py problem2/sample-logs/nginx-access.log --top 3
Log report for problem2/sample-logs/nginx-access.log
Requests:         37
404 errors:       12 (32.4%)
Unreadable lines: 0

Status codes
       24  200
        1  400
       12  404

Top 3 most requested pages
       18  /
        6  /about.html
        6  /old-page.html

Top 3 IP addresses
       16  172.31.250.11
       11  172.31.250.12
        7  172.31.250.13

Top 3 pages with 404 errors
        6  /old-page.html
        4  /missing.html
        1  /admin
```

Run the tests:

```bash
pip install pytest
python -m pytest problem2
```

The sample logs come from a real Nginx and a real Apache server. I sent both the same 37 requests, so I knew the right numbers before the script ran.

## Limits

- The certificate is self-signed, so browsers do not trust it by default.
- Wisecow is fine for a demo, but not for real traffic.
- The health checker only looks at the status code. A page that says "error" with status 200 counts as up.
- The time limit of the health checker is for every single wait, not for the whole answer. A server that sends a few bytes every second can take longer.
- The log analyzer only knows the default log format. Lines in another format are counted as unreadable.

## How I worked

I used Claude Code for a lot of the coding, and I can explain how it works.
