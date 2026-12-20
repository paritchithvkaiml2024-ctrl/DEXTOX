# Fifty implementation-grounded viva questions

1. **Why DEXTROX?** To explore explicit, patient-controlled recall, guidance, choices and communication assistance; medical benefit has not been established.
2. **What is the main contribution?** Integration of approved facts, deterministic workflows, scoped access and uncertainty handling—not a newly trained foundation model.
3. **Why FastAPI?** Typed request validation, dependency-based authorization and an existing Python AI integration stack.
4. **Why SQLite?** Local persistent transactions with limited operational complexity, subject to measured concurrency limits.
5. **Is the entire live database encrypted?** No. Sensitive payloads use Fernet; metadata remains SQLite-readable.
6. **What encrypts backups?** A separate caller-supplied Fernet key encrypts a complete consistent snapshot.
7. **Where are keys shipped?** Nowhere in the release; operators retain keys privately and separately.
8. **How are credentials stored?** As digests in authentication contracts, not deployment plaintext token values.
9. **How do roles differ?** Patients control their confirmations; assigned caregivers manage approved information and review authorized shared requests.
10. **Can a caregiver self-assign another patient?** No; assignments come from authorized provisioning/configuration.
11. **How is cross-patient access prevented?** Authorization resolves scope, and scoped database operations constrain reads and writes.
12. **What is logout?** Revocation of the current bearer credential plus local session cleanup.
13. **How is browser session conflict avoided?** Per-tab sessionStorage rather than shared localStorage credentials.
14. **What does token rotation do?** Atomically replaces the valid digest through the existing rotation mechanism.
15. **Why version fields?** To reject stale actions and prevent unintended concurrent changes.
16. **Why immediate transactions?** To serialize critical read-check-write transitions in SQLite.
17. **How is duplicate sending prevented?** Confirmation updates the same persistent message atomically and returns existing delivery on retries.
18. **Does object detection advance tasks?** No. Explicit patient confirmation remains required.
19. **What is a guided workflow?** An approved definition plus durable session progress and allowed deterministic transitions.
20. **Can a patient pause or cancel?** Existing workflow controls support these explicit transitions.
21. **How are memories trusted?** Only scoped, approved, active and visible facts qualify for relevant retrieval paths.
22. **Is lexical retrieval semantic AI?** No; it uses token-count cosine similarity and is documented separately.
23. **What semantic option exists?** Optional FastEmbed embeddings and Qdrant cosine search.
24. **What face detector is configured?** Optional facenet-pytorch MTCNN.
25. **What embedding network is configured?** Optional InceptionResnetV1 with pretrained VGGFace2 weights.
26. **Was that model trained here?** No; no independent training claim is justified.
27. **How are faces compared?** Cosine similarity with a minimum threshold and runner-up margin.
28. **Is a threshold a validated confidence probability?** No; it is an application decision parameter.
29. **What happens to unknown faces?** They remain unknown or ambiguous rather than receive a guessed identity.
30. **How is multi-face input handled?** The matching path abstains instead of choosing one identity arbitrarily.
31. **What object model is optional?** Ultralytics YOLO with configured weights.
32. **What is its measured mAP here?** Not measured on a labeled native-object dataset; adapter tests are not mAP evidence.
33. **How are choices generated?** Filter approved available candidates, then rank deterministically using configured contextual preferences.
34. **Does passive behavior update preferences?** Learning is restricted to explicit confirmed feedback under the consent contract.
35. **Can preferences be corrected?** Existing correction, reset and disablement workflows are supported and tested.
36. **What reads payment screenshots?** Local optional RapidOCR/ONNX Runtime or Tesseract with bounded preprocessing.
37. **Does OCR confidence equal extraction accuracy?** No; reported engine scores are not independent accuracy measurements.
38. **Can DEXTROX pay money?** No. Review acknowledgement never authorizes or executes a payment.
39. **Does a warning confirm fraud?** No. Warnings are explainable advisory indicators, not fraud verdicts.
40. **How is financial privacy handled?** In-memory images, conservative sensitive-content rejection, encrypted summaries and scoped retention.
41. **How are incomplete phrases reconstructed?** Curated bilingual equivalents where recognized, otherwise verbatim text and patient editing/clarification.
42. **Is translation general-purpose?** No; supported curated equivalents and explicit unavailable-translation handling are documented.
43. **Can the LLM invent a recipient?** Its output is restricted and validated; recipient selection is explicit and independent.
44. **What happens when the LLM fails?** Deterministic local fallback remains available; no successful external delivery is invented.
45. **Where do messages go?** Only the internal assigned-caregiver inbox after explicit confirmation.
46. **What provides speech recognition and output?** Browser Web Speech APIs, with device/provider-specific support and manual fallback.
47. **What is measured speech WER?** Unmeasured: no documented recorded-audio corpus was evaluated.
48. **What performance claim is supported?** Narrow synthetic TestClient load and documented fixture timings, not total production capacity or a proven optimization speedup.
49. **What blocks production readiness?** Native model acceptance, full E2E, independent security/dependency checks, accessibility evaluation and operational deployment/recovery validation.
50. **What individual contribution can be claimed?** Only work supported by source/version history and actual test evidence; authorship percentages and unsupported resume achievements must not be invented.
