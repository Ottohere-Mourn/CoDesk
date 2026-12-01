# Upstream Provenance

All three source repositories were copied into this batch's `upstream/` subtree. The upstream copies are isolated from task code; the production episodes use the host-side deterministic engines in `engines/` and the locally served UI in `engines/<game>/static/`.

| Game | Repository | Pinned commit | License |
|---|---|---|---|
| Hanabi | `https://github.com/andrwmillr/hanabi` | `8cc5fc1251d725ee42ebf8c6756fdd31a913259b` | MIT |
| Sky Team | `https://github.com/dmytro-mz/sky-team` | `1421f2320cc373cd7273f065ed942662203b4074` | MIT |
| The Last Door | `https://github.com/netcodermike/multiplayer-escape-room` | `f3be33102f75a98458de15797355803da48dc145` | MIT |

The active Sky Team copy has the Google Fonts preconnect/stylesheet dependency removed. The pilot also uses its own no-timer discrete cockpit rules and same-origin host UI/API; it does not call upstream hosted APIs. Original candidate directories were not edited.
