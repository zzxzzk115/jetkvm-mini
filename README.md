# JetKVM Mini W eduroam catalog

[Source and installation guide](https://github.com/zzxzzk115/jetkvm-mini/blob/eduroam/tools/eduroam/README.md) · [Daily checks](https://github.com/zzxzzk115/jetkvm-mini/actions/workflows/eduroam-catalog.yml)

The device verifies the signature of [latest.jkc](https://raw.githubusercontent.com/zzxzzk115/jetkvm-mini/eduroam-feed/latest.jkc) using the publisher key included in the firmware. Import this file only through the eduroam panel. Never flash it as firmware.

Derived from the public [geteduroam directory](https://discovery.eduroam.app/v3/discovery.json) and [eduroam CAT](https://cat.eduroam.org/) profiles. No end-user credentials are included. This community project is independent of JetKVM and eduroam.
