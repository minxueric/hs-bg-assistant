# hs-bg-assistant-content

Single source of truth for **all data the assistant uses**: per-build card
data, ability DSL, hero stats, and the weekly meta snapshot.

Layout
------

```
manifest.json                  # what builds exist, where to fetch them, sha256
public_key.pem                 # Ed25519 public key (clients embed this)
builds/<build_number>/
    cards.json                 # mirrored from HearthstoneJSON
    abilities.json             # community-maintained DSL
    heroes.json
    plugins/                   # OPTIONAL — Python escape-hatch handlers
meta/<iso_week>/
    snapshot.json              # aggregated tier list / comps / weights
scripts/                       # GitHub Actions helpers
```

Updating policy
---------------

* **Cards**: a scheduled workflow runs every six hours; when a new
  ``buildNumber`` shows up on HearthstoneJSON the workflow opens a PR with the
  new ``builds/<n>/cards.json`` and an updated ``manifest.json``.
* **Abilities**: hand-written DSL. A PR template asks the contributor to link
  the official patch notes and to add a regression case under
  ``backend/tests/golden_battles/`` to lock the behavior down.
* **Meta**: a daily workflow scrapes Firestone + HSReplay + a curated Chinese
  source (NGA / 旅法师) and produces the next ``meta/<week>/snapshot.json``.

Signing
-------

Once the Ed25519 key in this repo is provisioned (in ``GitHub Secrets`` as
``CONTENT_SIGNING_KEY``), the release workflow signs ``manifest.json`` and
publishes the signed copy.  Clients then refuse any manifest without a valid
signature.
