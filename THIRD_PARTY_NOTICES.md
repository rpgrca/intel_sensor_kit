# Third-party notices

## rpgrca/smart_kit_sdk (original project)

This repository is a local-first rewrite of the author's earlier project:

- **Project:** `rpgrca/smart_kit_sdk`
- **URL:** https://github.com/rpgrca/smart_kit_sdk

The earlier project explored the vendor cloud API in 2023 and provided the
starting point, test style, and motivation for this rewrite. It is credited
here as project provenance. The archived repository is not modified by this
project.

## bgh_smart

This project reuses protocol knowledge and, in the future, may reuse portions of
the local UDP implementation from:

- **Project:** `firtman/bgh_smart`
- **URL:** https://github.com/firtman/bgh_smart
- **License:** MIT

The `bgh_smart` project is distributed under the MIT License. If code is copied
or adapted from it, the original copyright notice and the MIT license text must
be retained.

## Official BGH Smart Control app

The local protocol was also studied by interoperability analysis of the official
BGH Smart Control Android application. No proprietary code or assets from that
application are included in this repository. The analysis was limited to
understanding the wire protocol needed to operate the hardware without the
vendor cloud.

## HPA-4911 community documentation

Thanks to the community contributors who documented the IR-unit linkage, codec
learning, beep test, and sensor configuration procedures.

## AI-assisted development

Protocol analysis, Python and Android implementation, tests, documentation, and
deployment were produced with the OpenCode coding agent using DeepSeek V4.1
Flash 1017.

If you believe a required attribution is missing, please open an issue.
