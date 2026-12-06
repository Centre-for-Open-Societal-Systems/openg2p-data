Refer to contribution guidelines 
[here](https://github.com/OpenG2P/openg2p-documentation/blob/1.0.0/community/contributing-to-openg2p.md).

## Branches, environments and promotion

| Branch | Purpose | Deploys to |
| --- | --- | --- |
| `develop` | Integration branch. Every change is a pull request into `develop`. | New Dev |
| `staging` | What runs on staging. Changes only through a promotion pull request. | staging |
| `main` | Released code; release tags are cut here. | (release) |

1. Branch from `develop` (`feat/...`, `fix/...`, `ci/...`, `docs/...`) and open the pull request against `develop`. Merge once the checks are green and the change is reviewed.
2. The merge builds and delivers to New Dev automatically.
3. **Promotion:** a maintainer opens one pull request `develop` → `staging` and merges it with a merge commit (no squash or rebase, so `staging` keeps the commits New Dev ran). The push to `staging` builds and delivers to staging. Staging builds are started only by that push, never by a branch scan.
4. Never commit to `staging` directly. A fix goes into `develop` first and is promoted.
5. Release: pull request `staging` → `main` after staging sign-off, then tag.

Requested protection for `develop` and `staging` (set by an organisation admin): pull request required, checks green, no force push, no deletion. The default branch should be `develop`.

**This repository**

- Jenkins job: OAN Helm & Data » openg2p-data
- `develop`: builds the seed image `eoan/openg2p-data/master-data-db-seed` and pins it in oan-helm's dev values (New Dev)
- `staging`: validated only; the seed image staging runs is pinned in oan-helm's staging values. After a promotion, pin the image New Dev ran for this commit there
- Versions: `eoan/<repo>/<image>:<version>-develop.<build>` (the image tag equals the chart version where there is a chart); tags are immutable, so the version is raised whenever the Jenkins job is recreated
