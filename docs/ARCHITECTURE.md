# Architecture (planned and current state)

The initial implementation separates pure moderation logic (`engine/aip/core.py`) from future GitHub transport, local persistence, desktop UI, and static site generation. The rule engine currently parses the expected Issue Form heading sequence and evaluates submitted metadata against facts supplied by a caller. It does not fetch GitHub data, persist quota history, or publish decisions.

The target architecture adds a Windows AIP Control Center, SQLite persistence, GitHub App client, local static catalog/site generator, audit log, backups, and security controls. Those components are not yet implemented.
