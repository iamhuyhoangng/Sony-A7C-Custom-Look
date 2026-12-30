# RC2.1 hotfix independent QA — harness_v2 35 cases on REAL candidate

- Candidate zip SHA-256: `e80ef33386600bc21aece8aed89639adbad40c2045098c0b58f70ca98600d4ee` (recomputed match: True)
- Acceptance gate (label=candidate): **PASS** executed 35/35, PASS 35, FAIL 0, ERROR 0
- Gate reasons: []
- Dependency: zip bundles app/ + tools/ (Option B), frozen/ external; adapter uses candidate tree only (no mirror deps), app/core.py LF SHA-256 `7eebd725e455999ffddc6a11c2cc9d126f62b91c774f327baac0abff209ad774` = pinned; frozen looks unavailable without frozen/ (freeze_ok=False).
- state_recovery: candidate export/restore_state_blob_b64 called for real inside checksummed QA envelope carrying contract alias map + generation offset; corrupt -> STATE_CORRUPT preserved.
- Locks: freeze ACTIVE, real camera NO-GO, isp_sync_gate=0, 0/18.

| Case | Status | Evidence / error |
|---|---|---|
| HELLO-01 | PASS | {"adapter_name": "rc21-candidate-adapter", "candidate_id": "HOANG_A7C_RC21_HOTFIX_FINAL zip-sha256:e80ef33386600bc21aece8aed89639adbad40c2045098c0b58f70ca98600d4ee", "capabilities": ["lut_import", "processing_jobs", "render_liveview_jpeg", "resource_stats", "rollback", "snapshot", "state_recovery",  |
| LUT-VALID-17 | PASS | {"grid": 17, "lut_sha256": "73447f6a0bb59b87dc55a44bc5fabb9f2f7179f3685df308caf8f91bc61ae38a", "byte_len": 132740} |
| LUT-VALID-32 | PASS | {"grid": 32, "lut_sha256": "ac74c2aa1b6762595d06999b561dd109fe3587b9d297adfe8a117956eecba1be", "byte_len": 884825} |
| LUT-VALID-33 | PASS | {"grid": 33, "lut_sha256": "aaea12030c100bff1a8b120a895b3ebc70ca84b556cfc165a1732f7e9b13f51e", "byte_len": 970388} |
| LUT-VALID-65 | PASS | {"grid": 65, "lut_sha256": "e623fc6923efff9a802be54a0ed0a2f27fb7365a0d8c01e2f4322d1a3439b627", "byte_len": 7414964} |
| LUT-MALFORMED-TOKEN | PASS | {"error_code": "MALFORMED_LUT", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-MALFORMED-COLUMNS | PASS | {"error_code": "MALFORMED_LUT", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-MALFORMED-HEADER | PASS | {"error_code": "MALFORMED_LUT", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-MALFORMED-EXTRA | PASS | {"error_code": "MALFORMED_LUT", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-MALFORMED-SHORT | PASS | {"error_code": "MALFORMED_LUT", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-NAN | PASS | {"error_code": "NON_FINITE_VALUE", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-INF | PASS | {"error_code": "NON_FINITE_VALUE", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-NEG-INF | PASS | {"error_code": "NON_FINITE_VALUE", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-OUT-OF-RANGE | PASS | {"error_code": "VALUE_OUT_OF_RANGE", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-GRID-UNSUPPORTED-66 | PASS | {"error_code": "GRID_SIZE_UNSUPPORTED", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-GRID-UNSUPPORTED-1 | PASS | {"error_code": "GRID_SIZE_UNSUPPORTED", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-HASH-MISMATCH | PASS | {"error_code": "HASH_MISMATCH", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-GRID-MISMATCH | PASS | {"error_code": "GRID_MISMATCH", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-PARTIAL-TRUNCATED | PASS | {"error_code": "MALFORMED_LUT", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-PARTIAL-EMPTY | PASS | {"error_code": "PARTIAL_FILE", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-PARTIAL-TWO-PHASE | PASS | {"error_code": "PARTIAL_FILE", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-MUTATE-DURING-READ | PASS | {"error_code": "SOURCE_MUTATED_DURING_READ", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-FAILED-PRESERVES | PASS | {"attempts": ["MALFORMED_LUT", "NON_FINITE_VALUE", "MALFORMED_LUT"], "preserved_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LUT-LOOK-ID-CONFLICT | PASS | {"error_code": "LOOK_ID_CONFLICT", "state_digest": "5e81cb510d4f8fcd5d1f288b58c0219c0c7e8407db335354566cabe089d4d48a"} |
| LOOK-ROLLBACK | PASS | {"rollback_sequence": ["look_b", "look_a", "builtin:none"]} |
| LOOK-SWITCH | PASS | {"switched_to": "look_a"} |
| LOOK-SWITCH-DURING-PROCESSING | PASS | {"job_look": "look_a", "current_look": "look_b", "job_generation": 3} |
| SNAPSHOT-CONSISTENCY | PASS | {"generations": [3, 4, 5, 6]} |
| CROSS-SESSION-WRONG-IMAGE | PASS | {"wrong_image_rejected": true, "cross_session_rejected": true} |
| STATE-RECOVERY | PASS | {"recovered_digest": "d6d550b84e7011fe3b07fa23c1b84007ce25990619b074e75a3da722ba6f34a2"} |
| STATE-RECOVERY-CORRUPT | PASS | {"corrupt_variants_rejected": ["byte_flipped", "empty", "garbage", "truncated"]} |
| METADATA-MISMATCH | PASS | {"fields_checked": ["bit_depth", "camera_model", "color_space", "firmware", "look_id", "lut_sha256"]} |
| LIVEVIEW-JPEG-SYNC | PASS | {"identity_output_sha256": "4a2a5ca392a57ae9cbabfc7c733f6897fe366cfe481fd98d46bbed63b8fc80ea", "shifted_output_sha256": "f0a14580ae16917bae941a941483307559fe12603c3b5c396e621ab5ff6c9492"} |
| RAM-CYCLES | PASS | {"cycles": 30, "baseline_allocated": 63303680, "final_allocated": 64794624, "baseline_handles": 4, "final_handles": 4} |
| SESSION-UNKNOWN | PASS | {"unknown_session_rejected": true} |
