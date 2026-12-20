# Known limitations and final blockers

- P1 acceptance gap: no verified native known/unknown face and object pipeline or consented/labeled datasets. Optional packages absent. The pinned FaceNet/Torch stack failed a resolution-only check on CPython 3.14 (see VISION_DEPENDENCY_RESOLUTION.txt).
- P1 acceptance gap: no complete speech-device/WER, all-control E2E or WCAG 2.2 AA acceptance.
- P1 acceptance gap: bounded security checks do not establish comprehensive penetration/deployment readiness.
- P2: whole-system resource/inference capacity unmeasured; API-only load excludes native inference. CPU/RSS are process metrics, not whole-machine utilization.
- P2: restore atomic publication requires hard-link support; full power-loss durability and backup key escrow operations unverified.
- P2: dashboard is still a long stacked page; one-shot navigation is not comprehensive contextual voice control.
- P2: translation is curated only; lexical retrieval is not native semantic embeddings.
- P3: more realistic usability/dataset/scale validation needed.

No clinical validation, external emergency dispatch or autonomous payment capability.
