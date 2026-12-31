# Where this copy comes from

| Source | What is used |
|---|---|
| [wattferry/ha-gac-connect](https://github.com/wattferry/ha-gac-connect) (MIT) | The integration, with its full history |
| [Pull request 11](https://github.com/wattferry/ha-gac-connect/pull/11) by leecaochang | The base of this copy: more sensors, controls, alerts, cards and all regions |
| [gac-connect](https://pypi.org/project/gac-connect/) (MIT) | The library, unmodified, from PyPI |
| [VRmagician/aion-cockpit-pwa-releases](https://github.com/VRmagician/aion-cockpit-pwa-releases) | Showed how GAC's email sign-in works. It is published compiled and without a licence file, so none of its code is copied |

## Added here

- `email_login.py`: sign-in with an email address (and small hooks in `config_flow.py`).
- `app_version.py`: reports a current GAC app version, without which GAC may not send codes.
- `lock_state.py`: reads a locked Aion V as locked, after danielwys/ha-gac-connect (MIT).
- `.github/upstream/` and `.github/workflows/upstream.yml`: a daily check that adds to the
  issue *Upstream news* what is new in the sources above, all their forks and branches,
  their pull requests and issues, and new repositories that look related.

## Merging an update

```sh
git remote add upstream https://github.com/wattferry/ha-gac-connect   # once
git fetch upstream main pull/11/head:upstream-pr11
git merge upstream-pr11        # or upstream/main, once pull request 11 is merged there
python -m pytest -q
python .github/upstream/check.py --record
```

Then commit and push. This repository has no releases, so HACS installs the main branch and
offers each new commit on it as an update.
Cockpit app changes cannot be merged, only compared and re-implemented where useful.
