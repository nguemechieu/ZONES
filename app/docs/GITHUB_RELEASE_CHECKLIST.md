# GitHub and TradeAdviser release checklist

## Source and development gate

- [ ] Owner-reviewed version in app/src/version.py; clean exact commit on reviewed release branch.
- [ ] Dev/master CI passes on the exact reviewed revision (Windows/Linux).
- [ ] Dependency, security and secret audit completed; source licenses/distribution rights reviewed.
- [ ] Git LFS assets resolved, current source EA and websocket include present.
- [ ] Windows candidate workflow or approved local release script completed without skipping tests.

## Verification (do not publish yet)

- [ ] Candidate manifest includes the correct source commit and all required files.
- [ ] Windows installer signed with authorized trusted certificate and verified; ZIP integrity verified. Regenerate and compare checksum evidence after any signing or rebuild.
- [ ] Clean Windows install/upgrade/uninstall and portable ZIP smoke checked; GUI assets visible.
- [ ] Local dashboard, metrics and bridge ports remain restricted; no secrets or runtime data in artifacts.
- [ ] MetaEditor compilation, demo trade authorization, acknowledgement/restart recovery and exact broker reconciliation verified (no live funds).
- [ ] Independent security/eligibility review and owner approval documented.

## Publication only after owner approval

- [ ] User promotes reviewed commit and creates matching vX.Y.Z tag/release from that exact commit.
- [ ] Attach the reviewed Windows installer, ZIP and detached artifact manifest with exact sizes/digests.
- [ ] Record notes with known limitations, prerequisites and rollback/upgrade guidance.
- [ ] Approve only those immutable versioned artifact URLs for TradeAdviser.org/download. Do not automatically import old GitHub assets, replace bytes at a version URL or treat a candidate as stable.
- [ ] Check catalog version, platform, checksum and file download against the approved manifest, then verify withdrawal and support process.

No automatic package/image publication or live financial action is performed by candidate workflows.
