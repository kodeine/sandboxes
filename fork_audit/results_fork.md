# Snapshot-fork audit results

Canary: `0e2bab07c5a0408a`  Token: `295b2526b7af471f`

| Provider | Status | /dev/shm leak | env leak | entropy collisions |
|---|---|---|---|---|
| e2b | ok | RED | RED | 0 |
| modal | ok | green | RED | 0 |
| runloop | ok | green | RED | 0 |
| morph | skipped-no-credentials | — | — | — |
| cloudflare | skipped-no-credentials | — | — | — |
