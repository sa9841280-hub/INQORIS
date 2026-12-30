# Research inventory - 2026-12-30

This file contains only relative paths, sizes, SHA-256 hashes, and class labels.
It contains no file contents, no credentials, and no secret values.

## Preservation before untracking

Before any `git rm --cached` command, all files under `research/` in the working tree were copied to two private folders outside the release tree.
Each copy keeps the `research/` relative path under its private folder.
Both copies were compared byte for byte with the working tree before untracking.

| Check | Result |
| --- | --- |
| Working tree files under `research/` | 410 |
| Working tree total bytes under `research/` | 2,004,039 |
| Private copy 1 | `C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\INQORIS-Research-Private-1` |
| Private copy 2 | `C:\Users\austi\OneDrive\Desktop\CHAOESMIND ALL\INQORIS-Research-Private-2` |
| Private copy 1 files / bytes / mismatches | 410 / 2,004,039 / 0 |
| Private copy 2 files / bytes / mismatches | 410 / 2,004,039 / 0 |
| Working tree files deleted | 0 |

After untracking, the working tree and both private copies were checked again against the inventory: 0 mismatches in the working tree and 0 mismatches in each copy.

## Tracked counts and bytes

| Point in time | Tracked files under `research/` | Tracked bytes under `research/` |
| --- | ---: | ---: |
| Before untracking | 45 | 376,646 |
| After untracking | 37 | 264,217 |
| Untracked from the index in this round | 8 | 112,429 |

Untracked paths were removed from the Git index with `git rm --cached`, path by path.
Their working tree files remain on disk and were added to `.gitignore`.
History was not rewritten, and no working tree file was deleted.

## Untracked Class D and Class E paths

These 8 paths are named by `docs/RESEARCH_UNTRACKING_PROPOSAL_2026-12-30.md`.

| Relative path | Class | Tracked bytes | Action |
| --- | --- | ---: | --- |
| `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md` | D | 10351 | Untracked, kept on disk, added to `.gitignore` |
| `research/CHAOSMIND_V0_1_RELEASE_CANDIDATE_REPORT.md` | D | 9898 | Untracked, kept on disk, added to `.gitignore` |
| `research/CHAOSMIND_V0_1_RELEASE_PREPARATION.md` | D | 9394 | Untracked, kept on disk, added to `.gitignore` |
| `research/CHAOSMIND_V0_1_TECHNICAL_REVIEW.md` | D | 11874 | Untracked, kept on disk, added to `.gitignore` |
| `research/prior_art/COMPETITIVE_LANDSCAPE.md` | D | 21648 | Untracked, kept on disk, added to `.gitignore` |
| `research/prior_art/RESEARCH_GAPS.md` | D | 15836 | Untracked, kept on disk, added to `.gitignore` |
| `research/PHASE_2_3_ENVIRONMENT_SETUP.md` | E | 29359 | Untracked, kept on disk, added to `.gitignore` |
| `research/PHASE_2_4_SECURITY_AUDIT.md` | E | 4069 | Untracked, kept on disk, added to `.gitignore` |

## Class A kept tracked

| Relative path | Short reason kept |
| --- | --- |
| `research/prior_art/AUTONOMOUS_DISCOVERY_REVIEW.md` | Literature review or reference list; kept tracked as public research background. |
| `research/prior_art/CAUSAL_ENGINEERING_REVIEW.md` | Literature review or reference list; kept tracked as public research background. |
| `research/prior_art/EXPERIMENT_SELECTION_REVIEW.md` | Literature review or reference list; kept tracked as public research background. |
| `research/prior_art/GENERAL_ENGINEERING_REVIEW.md` | Literature review or reference list; kept tracked as public research background. |
| `research/prior_art/REFERENCES.md` | Literature review or reference list; kept tracked as public research background. |

## Class C kept tracked

Class C stays tracked in this round. Only the Class D and Class E paths above were untracked.

| Relative path | Short reason kept |
| --- | --- |
| `research/PHASE_1_1_ORDER_BIAS_SPEC.md` | Kept as historical Phase 1 order-bias specification evidence; not needed to run the product. |
| `research/PHASE_1_1_RESULTS.md` | Kept as historical Phase 1 order-bias results evidence; not needed to run the product. |
| `research/PHASE_1_BENCHMARK_SPEC.md` | Kept as historical Phase 1 benchmark specification evidence; not needed to run the product. |
| `research/PHASE_1_RESULTS.md` | Kept as historical Phase 1 results evidence; not needed to run the product. |
| `research/PHASE_2_10_INDEPENDENT_AUDIT.md` | Kept as historical Phase 2 audit evidence; not needed to run the product. |
| `research/PHASE_2_11_CORRECTIVE_ENGINEERING_PLAN.md` | Kept as historical Phase 2 corrective-plan evidence; not needed to run the product. |
| `research/PHASE_2_12_CORRECTIVE_IMPLEMENTATION_REPORT.md` | Kept as historical Phase 2 implementation evidence; not needed to run the product. |
| `research/PHASE_2_1_PILOT_RESULTS.md` | Kept as historical Phase 2 pilot-results evidence; not needed to run the product. |
| `research/PHASE_2_1_PROTOCOL_AUDIT.md` | Kept as historical Phase 2 protocol-audit evidence; not needed to run the product. |
| `research/PHASE_2_2_ISOLATION_ASSESSMENT.md` | Kept as historical Phase 2 isolation-assessment evidence; not needed to run the product. |
| `research/PHASE_2_4_REFERENCE_MAP_REPORT.md` | Kept as historical Phase 2 reference-map evidence; not needed to run the product. |
| `research/PHASE_2_4_SELECTOR_HARNESS_REPORT.md` | Kept as historical Phase 2 selector-harness evidence; not needed to run the product. |
| `research/PHASE_2_5_DIAGNOSTIC_MODEL_VALIDATION.md` | Kept as historical Phase 2 diagnostic-model evidence; not needed to run the product. |
| `research/PHASE_2_5_EVALUATION_READINESS.md` | Kept as historical Phase 2 readiness evidence; not needed to run the product. |
| `research/PHASE_2_5_RUNTIME_STUDY.md` | Kept as historical Phase 2 runtime-study evidence; not needed to run the product. |
| `research/PHASE_2_6_DIAGNOSTIC_MODEL.md` | Kept as historical Phase 2 diagnostic-model evidence; not needed to run the product. |
| `research/PHASE_2_6_FAILURE_ANALYSIS.md` | Kept as historical Phase 2 failure-analysis evidence; not needed to run the product. |
| `research/PHASE_2_6_MAPPING_VALIDATION.md` | Kept as historical Phase 2 mapping-validation evidence; not needed to run the product. |
| `research/PHASE_2_6_READINESS_DECISION.md` | Kept as historical Phase 2 readiness-decision evidence; not needed to run the product. |
| `research/PHASE_2_6_ROBUSTNESS_RESULTS.md` | Kept as historical Phase 2 robustness-results evidence; not needed to run the product. |
| `research/PHASE_2_6_RUNTIME_MEASUREMENTS.md` | Kept as historical Phase 2 runtime-measurement evidence; not needed to run the product. |
| `research/PHASE_2_7_ABSTENTION_VALIDATION.md` | Kept as historical Phase 2 abstention-validation evidence; not needed to run the product. |
| `research/PHASE_2_7_FINAL_READINESS.md` | Kept as historical Phase 2 final-readiness evidence; not needed to run the product. |
| `research/PHASE_2_7_FULL_RUNTIME_CENSUS.md` | Kept as historical Phase 2 runtime-census evidence; not needed to run the product. |
| `research/PHASE_2_7_MAPPING_PRECISION.md` | Kept as historical Phase 2 mapping-precision evidence; not needed to run the product. |
| `research/PHASE_2_7_WRONG_REFERENCE_DETECTION.md` | Kept as historical Phase 2 wrong-reference evidence; not needed to run the product. |
| `research/PHASE_2_8_ADVERSARIAL_VALIDATION_SPEC.md` | Kept as historical Phase 2 adversarial-validation evidence; not needed to run the product. |
| `research/PHASE_2_8_DIAGNOSTIC_REDESIGN_SURVEY.md` | Kept as historical Phase 2 diagnostic-redesign evidence; not needed to run the product. |
| `research/PHASE_2_9_PROTOTYPE_RESULTS.md` | Kept as historical Phase 2 prototype-results evidence; not needed to run the product. |
| `research/PHASE_2_EXPERIMENT_PROTOCOL.md` | Kept as historical Phase 2 experiment-protocol evidence; not needed to run the product. |
| `research/PHASE_2_REAL_WORLD_BENCHMARK_SURVEY.md` | Kept as historical Phase 2 benchmark-survey evidence; not needed to run the product. |
| `research/RESEARCH_FINDINGS.md` | Kept as historical research synthesis; not needed to run the product. |

## Full inventory of `research/`

All 410 files on disk under `research/`, sorted by relative path.
`Status` shows the result after this round.

| # | Relative path | Bytes | SHA-256 | Status |
| ---: | --- | ---: | --- | --- |
| 1 | `research/APPROVAL_LOADER_SECURITY_REPORT.md` | 1467 | `09d726223b968253a31dbb483ca4c373d0535d2d641ff07ff027a5b61e7ee8b1` | Untracked (pre-existing, not in proposal) |
| 2 | `research/AUTHORIZATION_AND_SANDBOX_REVIEW.md` | 3793 | `14cefa319dc3e0ae87f6b350be262b63019e83161d4338da04703a26b5f13fab` | Untracked (pre-existing, not in proposal) |
| 3 | `research/AUTHORIZATION_GATE_REVIEW.md` | 2240 | `1da3cb9c597bbe48bf5e48d60116c13e800dfe0a60e6415f785c5a97e9481a5d` | Untracked (pre-existing, not in proposal) |
| 4 | `research/AUTHORIZATION_GRANT_REMEDIATION.md` | 3112 | `846b2da27ffc1f2f8d4e556a574b11fdd7ac1ce1acd40f7f345d7177c2f73b4c` | Untracked (pre-existing, not in proposal) |
| 5 | `research/AUTHORIZATION_LIFECYCLE_REMEDIATION.md` | 7858 | `b7d3ee83bbed6d833a1122f3c183c891ef22241e6cd594c65be0b2da570e760d` | Untracked (pre-existing, not in proposal) |
| 6 | `research/CHAOSMIND_ARCHITECTURE_AND_EXECUTION_TRACE.md` | 7031 | `cf007e145eace32ac028582ac252826981d375e6c92ceea3e04e0e4d1c0ac9c9` | Untracked (pre-existing, not in proposal) |
| 7 | `research/CHAOSMIND_BENCHMARK_VALIDITY_AUDIT.md` | 5740 | `acb7a2b07d73574555898ef792081ea742b28146cc7d335e914d4f17fb6c5e73` | Untracked (pre-existing, not in proposal) |
| 8 | `research/CHAOSMIND_CURRENT_CAPABILITY_MATRIX.md` | 5678 | `b29c84e018aad2b10035b84a87f0c2c28f1b06edbbbf5385c3840e65c73fada7` | Untracked (pre-existing, not in proposal) |
| 9 | `research/CHAOSMIND_SECURITY_AND_SANDBOX_AUDIT.md` | 4767 | `c9685374444d9b4d8377f4a41ecca5dd3ae76fa91f519daa05d89496762c2e44` | Untracked (pre-existing, not in proposal) |
| 10 | `research/CHAOSMIND_SECURITY_STATUS.md` | 6161 | `3d9297fa929e5911de84820efb923f4080ae570e1cb6aff58b3e6a8bd27ceea2` | Untracked (pre-existing, not in proposal) |
| 11 | `research/CHAOSMIND_V0_1_FINAL_PUBLICATION_REVIEW.md` | 10351 | `3fd9bc132498c28fe059c9cd3417591b581ce8726a2e004a65058d6c3491c955` | Untracked (Class D/E) |
| 12 | `research/CHAOSMIND_V0_1_RELEASE_CANDIDATE_REPORT.md` | 9898 | `bb8927e940e55453146ceb0bfa73e70040a9be82e703866902f544590e613b41` | Untracked (Class D/E) |
| 13 | `research/CHAOSMIND_V0_1_RELEASE_PREPARATION.md` | 9394 | `76f2b9f907691f586fcb8a29e999ceb68c64b064d6253c074a82535938bfbcdf` | Untracked (Class D/E) |
| 14 | `research/CHAOSMIND_V0_1_TECHNICAL_REVIEW.md` | 11874 | `e697c7b290bac97ff41139c9784ffdf6a43ed23439258fd45f9a5a9564eb2f90` | Untracked (Class D/E) |
| 15 | `research/COMPLETE_EXECUTION_SURFACE_REAUDIT.md` | 7565 | `8e66dc98f24a8e58ac83c2e93caa93c277af2889033204f08fa1e90822804152` | Untracked (pre-existing, not in proposal) |
| 16 | `research/COMPLETE_HISTORICAL_SECURITY_REPORT_INDEX.md` | 30663 | `857a77096ac506f1dd98f47dce5a7483eb239eecb1f3384c0e6d6a99f5db6053` | Untracked (pre-existing, not in proposal) |
| 17 | `research/CONSOLIDATED_SECURITY_REMEDIATION_REPORT.md` | 18349 | `9421d5b5cdd36e4604bd7a1366d1971e7418da0655266e417393cc96b1962158` | Untracked (pre-existing, not in proposal) |
| 18 | `research/CRITICAL_EXECUTION_SURFACE_REMEDIATION.md` | 9296 | `9956b75ee15d2f5c2da160441a56241486ad649c40203d1e6cf66a47c08e02a2` | Untracked (pre-existing, not in proposal) |
| 19 | `research/EVIDENCE_AND_MANIFEST_INTEGRITY_REPORT.md` | 6184 | `aaa22336016b225366e07bdc8ec50ac048905cf9d23269b4a23d46e86cef688f` | Untracked (pre-existing, not in proposal) |
| 20 | `research/EVIDENCE_JSONL_SECURITY_REPORT.md` | 1467 | `759118d7a792a5be7999b9ce2a798f4e6d58498f44103b81d17e7e5d5fce0bc3` | Untracked (pre-existing, not in proposal) |
| 21 | `research/EXECUTION_DISABLEMENT_VERIFICATION.md` | 3028 | `931c7980df456e3f702da41aaa99e5845af63a7e7d76c07dadd18c6d8cdf49ce` | Untracked (pre-existing, not in proposal) |
| 22 | `research/EXECUTION_SURFACE_FINAL_VERIFICATION.md` | 4115 | `c3c7162a72a9f0ab8a26cc8364a91dd78ae5bb5cab37b90749467658c5b4cba1` | Untracked (pre-existing, not in proposal) |
| 23 | `research/EXECUTION_TICKET_SECURITY_REVIEW.md` | 2228 | `fdcc75b017d39cc3a8a5007f3af734a607e5eaee14fb13ed4cf5090d500cc425` | Untracked (pre-existing, not in proposal) |
| 24 | `research/FILESYSTEM_PATH_AND_SPECIAL_FILE_SECURITY_REPORT.md` | 2079 | `804dce38510724ae0a26d14d14a763e38091a4bcfc935e2b02c54e7600b5302c` | Untracked (pre-existing, not in proposal) |
| 25 | `research/FINAL_ARCHITECTURE_INTEGRITY_REVIEW.md` | 4465 | `2d0cf139ae23e56846a312431219fa1ed88b0ac406a8ba573ec3453f48b74f77` | Untracked (pre-existing, not in proposal) |
| 26 | `research/FINAL_CHAOSMIND_PROJECT_STATUS.md` | 1010 | `f66c7637d6adb4a291c8dcc561523557679f6ad79fb59e48740a5d1f6cdcdc09` | Untracked (pre-existing, not in proposal) |
| 27 | `research/FINAL_F01_REMEDIATION_REPORT.md` | 2338 | `bcc9346c14336ab23cc70527f06a2da23fbe8c692266c123ff05280b12c17d48` | Untracked (pre-existing, not in proposal) |
| 28 | `research/FINAL_F01_REMEDIATION_ROUND2_REPORT.md` | 2073 | `8a94bc26e7e04654561ed8b76ebd9750a6856d0412c9b889869a904f3524784f` | Untracked (pre-existing, not in proposal) |
| 29 | `research/FINAL_F01_THREAT_MODEL_AND_REMAINING_RISKS.md` | 3813 | `9bd3c4c5e03f8b1feda242c4d4e1b6a083cb429f980e69f7e4d3b237dd6533c1` | Untracked (pre-existing, not in proposal) |
| 30 | `research/FINAL_F10_DOCUMENTATION_CONSISTENCY_REPORT.md` | 1545 | `0514e27a68a00caf8db64be50dea103975bf90b0ca52c5c6a7deef46ca313d3d` | Untracked (pre-existing, not in proposal) |
| 31 | `research/FINAL_F10_DOCUMENTATION_CORRECTION_REPORT.md` | 1331 | `8e1f6144c3feeb814c6e3ded37ba183f60395f2374793ee1efeff54a17e24525` | Untracked (pre-existing, not in proposal) |
| 32 | `research/FINAL_REMEDIATION_COMPLETION_DECISION.md` | 1643 | `c95cac71213c3557bfc057eb88b93d47b1cbe07e3d277700c8cb80caefc15347` | Untracked (pre-existing, not in proposal) |
| 33 | `research/FINAL_REMEDIATION_DECISION_ROUND2.md` | 1434 | `7dadb1f16808b3d9e082af16ee111aa61768618f267f6c97dd909e18b762b80f` | Untracked (pre-existing, not in proposal) |
| 34 | `research/FINAL_SAFE_TEST_VALIDATION_REPORT.md` | 1113 | `a24edb564762c24fe8d3f4b97e74207f9c105725ac5836da1cc10744cd2a780f` | Untracked (pre-existing, not in proposal) |
| 35 | `research/FINAL_SECURITY_AND_RELEASE_READINESS_DECISION.md` | 6163 | `de6790cec2e460afe8003d89e14b0a5563f60dc94e9cc8e8aea83b983c972da4` | Untracked (pre-existing, not in proposal) |
| 36 | `research/FINAL_TEST_VALIDATION_REPORT.md` | 3720 | `a02d4587622b28812961638730dfd785b5fcffc6f91405776058bfd56aeea118` | Untracked (pre-existing, not in proposal) |
| 37 | `research/GIT_AND_CHANGE_INTEGRITY_REPORT.md` | 1662 | `9be07fce24f4a4ea3bea816fcd974b4231afd41c17a07d15319e329f98d1d248` | Untracked (pre-existing, not in proposal) |
| 38 | `research/GIT_AND_CHANGE_INTEGRITY_REPORT_ROUND2.md` | 1562 | `610a49aa4c2fa674130df7ea7ee4095002f2192c50fb7d97339bee00fdd237da` | Untracked (pre-existing, not in proposal) |
| 39 | `research/HISTORICAL_REPORT_SUPERSESSION_INDEX.md` | 2007 | `77875a3c7f28c6c06b048c32393053780268d65bc620fdeabf3c9eb0e0553eed` | Untracked (pre-existing, not in proposal) |
| 40 | `research/IMPLEMENTATION_BACKLOG.md` | 5298 | `8245c8708bd1d451e95005942675ce985fa28fddac548b7f9a36694f47cb443b` | Untracked (pre-existing, not in proposal) |
| 41 | `research/IMPLEMENTATION_DECISION_LOG.md` | 2974 | `f47235a73000be10258d1aa010cab7a86e2ea73590315f5d4df353918b9311d3` | Untracked (pre-existing, not in proposal) |
| 42 | `research/IMPLEMENTATION_EXECUTION_LOG.md` | 8254 | `f2e923a67642ed4bb98c1776b99f8625938bd6e9815274d9878963558217422a` | Untracked (pre-existing, not in proposal) |
| 43 | `research/IMPLEMENTATION_FINAL_HANDOFF.md` | 13036 | `dd3eab4dc26f94c4a914193d3fd499babb0259618ce1a836aefa58f9c87104df` | Untracked (pre-existing, not in proposal) |
| 44 | `research/IMPLEMENTATION_MASTER_STATE.md` | 9823 | `b890cf4be5303d9f2dda0ff8a2992724c55c99eb56a9b1d079bb80f13d4c939e` | Untracked (pre-existing, not in proposal) |
| 45 | `research/IMPLEMENTATION_SECURITY_REPORT.md` | 9496 | `a14c9e4be734f7f70eb254e8d37486a493f6e4d3441d2556b656e35a14a1e1e6` | Untracked (pre-existing, not in proposal) |
| 46 | `research/IMPLEMENTATION_VALIDATION_REPORT.md` | 17617 | `3e57482448dafa0348e4366b21c5054d1d641630e893475d8d6f88b8d7a15d81` | Untracked (pre-existing, not in proposal) |
| 47 | `research/ISOLATION_AND_SIMULATION_CORRECTIONS.md` | 7328 | `e8b0a1dcce29748811b54adb8a0a3a4c86482174a1b0f41b650f2bfa12835430` | Untracked (pre-existing, not in proposal) |
| 48 | `research/ISOLATION_VERIFICATION_REMEDIATION.md` | 2228 | `1bd7e0faa427fa93f2af4fd843aac4f0bdaf965bf6fb4f0e633a6b2763310a5b` | Untracked (pre-existing, not in proposal) |
| 49 | `research/JSON_PARSING_SURFACE_INVENTORY.md` | 1995 | `555594322b296145ff67adfc50edb11e31578d1bdb12e5cb0dda187b1dc172eb` | Untracked (pre-existing, not in proposal) |
| 50 | `research/MALFORMED_INPUT_AND_ADVERSARIAL_TEST_REPORT.md` | 4790 | `80aa03a59d1aecca1fd740ca5a429e16eb1c2a339d75f9d866f3b07a6b8d5b79` | Untracked (pre-existing, not in proposal) |
| 51 | `research/MASTER_ARCHITECTURE_AND_GAP_REPORT.md` | 3836 | `b2a1c763bc54710e666371d25c16db445a5956f30c612d70bd46d491b0890d22` | Untracked (pre-existing, not in proposal) |
| 52 | `research/MASTER_COMPLETION_STATE.md` | 2839 | `9ac171f8c1d66ae19474bbb7ba0247ff7202dd3b453618db750a21750e7669d0` | Untracked (pre-existing, not in proposal) |
| 53 | `research/MASTER_DEPENDENCY_AND_LICENSE_AUDIT.md` | 1612 | `26b3daf4a02d65223f6f72f6982e975e7001105e2e97f443c19bf1bbfefe844e` | Untracked (pre-existing, not in proposal) |
| 54 | `research/MASTER_DOCUMENTATION_AUDIT.md` | 1799 | `a2489cfe2c408e2bf67f15df6fe23db9d2fc056b81a539045c61320c38ceebcd` | Untracked (pre-existing, not in proposal) |
| 55 | `research/MASTER_DOMAIN_INTEGRATION_REPORT.md` | 1650 | `bdd305fa7adfe9abc268f63a64474ae4d4d838c706f42462ac3135bf8123377a` | Untracked (pre-existing, not in proposal) |
| 56 | `research/MASTER_FINAL_PROJECT_STATUS.md` | 4356 | `4ecfd543f382fdc0084284b56a8bc243294004dd75e935e06f99f04c556bd7cb` | Untracked (pre-existing, not in proposal) |
| 57 | `research/MASTER_IMPLEMENTATION_REPORT.md` | 2782 | `0e8f2a0f8bb7687a71a3b1be09445073fd760f2d74137f544c2c0c3137ab3277` | Untracked (pre-existing, not in proposal) |
| 58 | `research/MASTER_INDEPENDENT_IMPLEMENTATION_VERIFICATION.md` | 6937 | `c154877b620485a89f1d04480796f22354eeeb9245b316497d52a7cf163dd434` | Untracked (pre-existing, not in proposal) |
| 59 | `research/MASTER_INDEPENDENT_REVIEW_REPORT.md` | 2409 | `d646197cae50168ca17200cb1850963b7bd5cb37828e5db40dc0b1a9810be1f1` | Untracked (pre-existing, not in proposal) |
| 60 | `research/MASTER_LEAKAGE_AND_PRIVACY_AUDIT.md` | 1888 | `703c38b935720c8bf0ed286a3260c36f318dc16a7343999ea43d2cfab33add91` | Untracked (pre-existing, not in proposal) |
| 61 | `research/MASTER_PROJECT_BASELINE_AUDIT.md` | 4452 | `e112aa104935d70c49107bce8878e8e59b29eb3919dd86a4f3512f081fab075b` | Untracked (pre-existing, not in proposal) |
| 62 | `research/MASTER_RELEASE_READINESS_REPORT.md` | 2400 | `cb47eea37eb448a983bfd4fd22021c2441b772bc5f0ee3b78f4d61b6637c34dd` | Untracked (pre-existing, not in proposal) |
| 63 | `research/MASTER_SANDBOX_ARCHITECTURE_REPORT.md` | 3212 | `f51cd02a47798ea0072991f5dddb71e13a072a0ea64bd22f78faff3e44df46cb` | Untracked (pre-existing, not in proposal) |
| 64 | `research/MASTER_SECURITY_AUDIT_REPORT.md` | 2863 | `5b492f13152d835dbeaa153abd8dab2b5281e969b17de3408b5178f666777867` | Untracked (pre-existing, not in proposal) |
| 65 | `research/MASTER_SECURITY_CONTAINMENT_REPORT.md` | 4498 | `303d94db6a8a2cc334bb28cd8eab9d7f0f6cd23e4f90b3c5bceb04ccf5cdbaac` | Untracked (pre-existing, not in proposal) |
| 66 | `research/MASTER_TRUST_SUBSYSTEM_REPORT.md` | 4230 | `9d02f6f8b1145b6c7fb6477c2698abe0a75bfacd3e5e52ec73d722c6c044a21c` | Untracked (pre-existing, not in proposal) |
| 67 | `research/MASTER_UNIVERSAL_CORE_REPORT.md` | 2075 | `29128843aa3cdb08e55571f52b4149e82d914c67fc37d9f92c234e69378f879e` | Untracked (pre-existing, not in proposal) |
| 68 | `research/MASTER_VALIDATION_AND_BENCHMARK_REPORT.md` | 2106 | `fe8a06557f9610a5f6bdefc7c6cf94daa6d3f6addd3f7c4c70fe8888e0ee294b` | Untracked (pre-existing, not in proposal) |
| 69 | `research/OVERNIGHT_AUTONOMOUS_MISSION_FINAL_REPORT.md` | 6184 | `43a3809493c5e588fd2be363b49daf471a1053870e3c519ac49ddc5f91923bc3` | Untracked (pre-existing, not in proposal) |
| 70 | `research/PHASE2_MODEL_VALIDATION_RESULTS.json` | 59807 | `23be9b025137f4220263d72aa0119a0381f1d3c91a209161af15ea25d84271b8` | Untracked (pre-existing, not in proposal) |
| 71 | `research/PHASE_1_1_ORDER_BIAS_SPEC.md` | 6383 | `83483b9da7042714eefc4f2fc96d224e7d7e2b964b80b08f594895c4155dcf7f` | Tracked (Class C) |
| 72 | `research/PHASE_1_1_RESULTS.md` | 11309 | `770460d66d1a57582cb653ca2836e713c1ce71b42777111958266d4fe5d276f1` | Tracked (Class C) |
| 73 | `research/PHASE_1_BENCHMARK_SPEC.md` | 12474 | `d38eb5c95fbb2f3a128bf4b610518879212285211d8b4d43059b78f48732926d` | Tracked (Class C) |
| 74 | `research/PHASE_1_RESULTS.md` | 12488 | `d7f66b4f3c27f118ea3ca0a40426193e31d820acce33db18c9a65a328d60db6e` | Tracked (Class C) |
| 75 | `research/PHASE_2_10_INDEPENDENT_AUDIT.md` | 9179 | `1bea368b7994043e2c3b7915c199e5ce749fec4cf784c9386a691808d5b2c74d` | Tracked (Class C) |
| 76 | `research/PHASE_2_11_CORRECTIVE_ENGINEERING_PLAN.md` | 9956 | `130ce821c0b0f56013ec9d82de877b0e19bcd22c2ffd9371c4f3729c92b4b909` | Tracked (Class C) |
| 77 | `research/PHASE_2_12_CORRECTIVE_IMPLEMENTATION_REPORT.md` | 3692 | `b1b9f1615420b07a9e3d150cc7f75cad385f59304b994d1b36ea40c026308475` | Tracked (Class C) |
| 78 | `research/PHASE_2_1_PILOT_RESULTS.md` | 8161 | `120caf794100ce3c57bdb207139e3631ea12d9c80aa1a0595d6c6d029105bf41` | Tracked (Class C) |
| 79 | `research/PHASE_2_1_PROTOCOL_AUDIT.md` | 16190 | `c16d49ec6e362c0708962142baf7af119b68ce7b7b7f4d444d5198f2fbca573d` | Tracked (Class C) |
| 80 | `research/PHASE_2_2_ISOLATION_ASSESSMENT.md` | 18604 | `b486edf5b0c7bbd22da89b905e7982e4e8bd5c1d06a68b306942a582e2d41969` | Tracked (Class C) |
| 81 | `research/PHASE_2_3_ENVIRONMENT_SETUP.md` | 29359 | `d1752207b061eb792975dd3f3dd66417a8af658b2f0f976f39cea5b7e4d7d7b0` | Untracked (Class D/E) |
| 82 | `research/PHASE_2_4_REFERENCE_MAP_REPORT.md` | 4639 | `2ad3161740567cde86b460556abf7cd640490d347af8584b7cfabbd99a55e4a2` | Tracked (Class C) |
| 83 | `research/PHASE_2_4_SECURITY_AUDIT.md` | 4069 | `2e8fc73df9be2210f1e02d4b16ca038a11337036588da9aa4380610d23de4c70` | Untracked (Class D/E) |
| 84 | `research/PHASE_2_4_SELECTOR_HARNESS_REPORT.md` | 5650 | `6323bff7cffd19f0bccea1f0c3556c8e32eaefbea2c71017cdb0a7611c0d28fa` | Tracked (Class C) |
| 85 | `research/PHASE_2_5_DIAGNOSTIC_MODEL_VALIDATION.md` | 3601 | `177a2311e22922aa5c7db4fa59dd3442f265f35948de7051962b888caa84df6a` | Tracked (Class C) |
| 86 | `research/PHASE_2_5_EVALUATION_READINESS.md` | 2093 | `bf6c66f01efd6f56d34cf287771e8fb2329aa0bd91feaa90a2678374f8c78efa` | Tracked (Class C) |
| 87 | `research/PHASE_2_5_RUNTIME_STUDY.md` | 2638 | `17a4b6dc1e2d1f7a44a546dbd7f49c5572b4afb680867b0d27e64289d19e05c3` | Tracked (Class C) |
| 88 | `research/PHASE_2_6_DIAGNOSTIC_MODEL.md` | 1307 | `2f08f194f56b3ef25733eff2c2c6f699e4cf0b6dbe9ade0ee1ac9e6702489051` | Tracked (Class C) |
| 89 | `research/PHASE_2_6_FAILURE_ANALYSIS.md` | 1809 | `9dddeb934d23d71c07b412b9a1c5790c27492c6d5c762efd9eeb932ec8603bb8` | Tracked (Class C) |
| 90 | `research/PHASE_2_6_MAPPING_VALIDATION.md` | 1349 | `0a1347618b02963a05fbe965c7afb22b63855557209d3ab8b6eb5b4d7866f04f` | Tracked (Class C) |
| 91 | `research/PHASE_2_6_READINESS_DECISION.md` | 835 | `38a0b0dbb9e9bcf09e6a03e7f71e213fd479ecfa24e8ef71d3733eae2a105b4f` | Tracked (Class C) |
| 92 | `research/PHASE_2_6_ROBUSTNESS_RESULTS.md` | 1228 | `0fca1eebe3cd0c40be912fd0ecc4e5090c6cd8e65ee5ec7daabd1f69202a731d` | Tracked (Class C) |
| 93 | `research/PHASE_2_6_RUNTIME_MEASUREMENTS.md` | 973 | `b4ac763235697b4b2858a10c6bec09b5072b9b3f1849ac8d447f406dc0b5cd30` | Tracked (Class C) |
| 94 | `research/PHASE_2_7_ABSTENTION_VALIDATION.md` | 979 | `0aa99fcdbeca5a79b98c764a91f24d36fe992c9c2bde949d9a900c321c166373` | Tracked (Class C) |
| 95 | `research/PHASE_2_7_FINAL_READINESS.md` | 1362 | `d800bcb086475ffeee20c64abc3a25e8cd69fa1deee9d42779ba87eef4a01e59` | Tracked (Class C) |
| 96 | `research/PHASE_2_7_FULL_RUNTIME_CENSUS.md` | 1140 | `449d255ca42c104aed6f90d9b3bf51e4d43102449df11dffff0f370b7c8a5f84` | Tracked (Class C) |
| 97 | `research/PHASE_2_7_MAPPING_PRECISION.md` | 1539 | `7297023e42ba877d96809b9f5939c4da21168d48ddb5ea10ea0971b07bad2d6b` | Tracked (Class C) |
| 98 | `research/PHASE_2_7_WRONG_REFERENCE_DETECTION.md` | 948 | `7c02a55418ecab17991b39f1628410cc7813f069492eb109f1f2363789393513` | Tracked (Class C) |
| 99 | `research/PHASE_2_8_ADVERSARIAL_VALIDATION_SPEC.md` | 2305 | `738818961c835686872de54f94156e43ced332107abb690aced5769ff5ae5862` | Tracked (Class C) |
| 100 | `research/PHASE_2_8_DIAGNOSTIC_REDESIGN_SURVEY.md` | 5421 | `9d83aaa9cb45c1ee237d80368ddc6b49fb43de623ce4ba2f81ad513ee72fd3f2` | Tracked (Class C) |
| 101 | `research/PHASE_2_9_PROTOTYPE_RESULTS.md` | 1563 | `305b0311b79dbb3a32648b9f05c50293da3a154b56e919dbd2d958921a2bb1f8` | Tracked (Class C) |
| 102 | `research/PHASE_2_EXPERIMENT_PROTOCOL.md` | 19709 | `d55f897c3e94fdf1319d39f915571a0a916128d59096371dccb2f9d1f9eff700` | Tracked (Class C) |
| 103 | `research/PHASE_2_REAL_WORLD_BENCHMARK_SURVEY.md` | 30495 | `6c225ebf4701297b70053a8d1202cf13005836d5dc8a15a2d402e33083d7de28` | Tracked (Class C) |
| 104 | `research/PHASE_3_0_ENGINEERING_DEMONSTRATION.md` | 1605 | `8c8ca50fba177c6198033cd1dbc622c4959e9554d47a99236970da1fdea23508` | Untracked (pre-existing, not in proposal) |
| 105 | `research/PHASE_3_2_CROSS_DOMAIN_INTEGRATION.md` | 1726 | `b65655de8b4c4b38b861104fb2eaecdfaa53f384544c5efb71139ecf5c0435f4` | Untracked (pre-existing, not in proposal) |
| 106 | `research/PHASE_3_4_REAL_WORLD_VALIDATION.md` | 1701 | `8c486653e99225915b53b2f8659be99dc8bc6a1b5d739ecedda91e2903d25387` | Untracked (pre-existing, not in proposal) |
| 107 | `research/PHASE_3_6_4_0_AUTONOMOUS_MISSION_REPORT.md` | 1739 | `79851f109a3e1ac85d01532d7c66f8875d88da36f754c6b34e2b38ac9cbed3a2` | Untracked (pre-existing, not in proposal) |
| 108 | `research/PHASE_4_2_GENERIC_DEBUGGING_INTELLIGENCE.md` | 1927 | `7e8bfcb6440ae219a4ba053bb33f15331bd5051aac5fa2abbf28b6b886db5ad5` | Untracked (pre-existing, not in proposal) |
| 109 | `research/PHASE_4_3_BLIND_DEBUGGING_VALIDATION.md` | 2268 | `57609231159354e9431f443bd70384a483d31dcd1db44f39daea4c24aa9a590e` | Untracked (pre-existing, not in proposal) |
| 110 | `research/PHASE_4_4_DYNAMIC_EVIDENCE_VALIDATION.md` | 2908 | `e5045545f56b4c5ca21d3ffd2d36d50044c88a541a86c6f806e456ec1a5ac336` | Untracked (pre-existing, not in proposal) |
| 111 | `research/PHASE_4_5_DIAGNOSTIC_RELIABILITY.md` | 2107 | `afc706f7845659c0fa7924c1846f367371f569c36b7a51df273677d5d96a6a62` | Untracked (pre-existing, not in proposal) |
| 112 | `research/PHASE_4_6_SANDBOX_SECURITY_AUDIT.md` | 1785 | `2ba4c40a36e4b8ad67e407e3fa5baef273584a87f0f6905e11cb76ff5a6c35cf` | Untracked (pre-existing, not in proposal) |
| 113 | `research/PHASE_4_7_GENERIC_PROJECT_VALIDATION.md` | 1443 | `a7f5528650d949fdd71d3d929e4c69fb790ef19d1a039da907c4c8f8296a9470` | Untracked (pre-existing, not in proposal) |
| 114 | `research/PHASE_5_0_UNIVERSAL_CORE_VALIDATION.md` | 1392 | `8d44dd0c246f3346abdde97c29a9d6560c6c3bc2d3115f834d3801c2c890de56` | Untracked (pre-existing, not in proposal) |
| 115 | `research/PHASE_5_1_CROSS_DOMAIN_EXPERIMENT_ENGINE.md` | 1362 | `282922bcaacbdbb23462e7c098dec82028b7c8eccb99df0930da4eb39d566cc2` | Untracked (pre-existing, not in proposal) |
| 116 | `research/PHASE_5_2_RELIABILITY_AUDIT.md` | 1147 | `9f9c1ae037471232bf724a8072948e6e1c117edaf39207cd9a6a604f01adbedb` | Untracked (pre-existing, not in proposal) |
| 117 | `research/PHASE_5_3_INTEGRATED_PROTOTYPE.md` | 1164 | `928c0db131685aedd422a05c3bc00f6f4b9e6d2593340804605c27018a7a8aae` | Untracked (pre-existing, not in proposal) |
| 118 | `research/PHASE_5_REPRODUCIBILITY_REPORT.md` | 5470 | `287e8b3dcfd59071c7980e622eaec7d82c2f9468230691a16f69e46814fd2624` | Untracked (pre-existing, not in proposal) |
| 119 | `research/PHASE_6_0_INDEPENDENT_EVIDENCE_AUDIT.md` | 9802 | `cfc4f01b17708d45af0351e82d05bb82d9be68d4ca60edcbcb2ad8320eada67e` | Untracked (pre-existing, not in proposal) |
| 120 | `research/PHASE_6_0_RELEASE_CANDIDATE_AUDIT.md` | 2010 | `0da4eccf9a51ec0e000a784364d0fea244100a2f53df3bbaf6bee299b57a2c3a` | Untracked (pre-existing, not in proposal) |
| 121 | `research/PHASE_6_1_BENCHMARK_RESULTS.json` | 30320 | `2e7c7f83f9b35267bd1e4de4ce653bf0a30bafd48c70e5ec1f2a7e7fb16ca046` | Untracked (pre-existing, not in proposal) |
| 122 | `research/PHASE_6_1_BLIND_VALIDATION_REPORT.md` | 4210 | `1b71d446eec452ad57a06a1fbbe3032fe1a4c58faf182c6635b31df1e8f1d8a2` | Untracked (pre-existing, not in proposal) |
| 123 | `research/PHASE_6_1_LEAKAGE_AUDIT.md` | 2216 | `db7eeef58ca874b7ba1829dac62cdf4c7f362c815cbbd8294deaa7608ef62848` | Untracked (pre-existing, not in proposal) |
| 124 | `research/PHASE_6_1_REPRODUCIBILITY_REPORT.md` | 985 | `9837c77ee11734a9ae03c89a4e857e8c06259719382237528f2fa82ad01b36b9` | Untracked (pre-existing, not in proposal) |
| 125 | `research/PHASE_6_2_DIAGNOSIS_RESULTS.json` | 2361 | `92d2bf23baab2a530e0e5ec9a21ac765b45bbfb7b8fd8ea5282982f1c2163d7a` | Untracked (pre-existing, not in proposal) |
| 126 | `research/PHASE_6_2_FAILURE_ANALYSIS.md` | 3694 | `ce1d87fd05fbb861df51c0865ea717d9c2de0af3300099e40aebf84993ac24ca` | Untracked (pre-existing, not in proposal) |
| 127 | `research/PHASE_6_2_LINE_LEVEL_EVIDENCE_REPORT.md` | 2243 | `d551ea9038c93689c6cf9ca6a673c80b13c146b9c150602c9b9c60daba7bc28f` | Untracked (pre-existing, not in proposal) |
| 128 | `research/PHASE_6_2_MULTI_DEFECT_ANALYSIS.md` | 2000 | `47089ea5f5a683dcef873cefbcd233609c5284ff767bdc6de55661353ff44922` | Untracked (pre-existing, not in proposal) |
| 129 | `research/PHASE_6_2_REAL_WORLD_VALIDATION_REPORT.md` | 6923 | `189c2a7df67c4dd53ac3d251ebc99c861bdae4b8386fc8f20c826f17873f78e1` | Untracked (pre-existing, not in proposal) |
| 130 | `research/PHASE_6_2_REPOSITORY_PROVENANCE.md` | 2755 | `161de9145590b214aee782c269c37ac4d99cb2684cca0195fc179aee177d2e27` | Untracked (pre-existing, not in proposal) |
| 131 | `research/PHASE_6_3_BENCHMARK_ADAPTER_REPORT.md` | 4313 | `392113f9844f9accac7539bf2332d03bd62f601dc2669c4da08a059a43bafe8d` | Untracked (pre-existing, not in proposal) |
| 132 | `research/PHASE_6_3_BENCHMARK_RESEARCH.md` | 5010 | `fafaf7cfa1a750cfa52a95bb17268960ae5110b56d665fc5801166513071bbe4` | Untracked (pre-existing, not in proposal) |
| 133 | `research/PHASE_6_3_REPOSITORY_PROVENANCE.md` | 5337 | `4df0a3ed84a41f5196ec0f2500d08359c7710df9de1c071efc8401b9a3f1e2e3` | Untracked (pre-existing, not in proposal) |
| 134 | `research/PHASE_6_3_REPRODUCIBILITY_REPORT.md` | 3307 | `2e670ed39f8f1897f8d0810f7521a33da2cf03bf89635943e3f258ca8c348e61` | Untracked (pre-existing, not in proposal) |
| 135 | `research/PHASE_6_3_SAFE_EXECUTION_DESIGN.md` | 4177 | `b49e9899a5a4a8da552971fce17980211805b9cf59175a671735052f884677b8` | Untracked (pre-existing, not in proposal) |
| 136 | `research/PHASE_6_3_VALIDATION_RESULTS.json` | 7709 | `9c64dfab93530d63cab14c22b048cbc894be66b0cd5b0ecf41d45346d4b703c1` | Untracked (pre-existing, not in proposal) |
| 137 | `research/PHASE_6_4_FINAL_REPORT.md` | 7159 | `4c7c62912593da1914b6bd201e08d7004b4df0faf237d0109984d80c064214f4` | Untracked (pre-existing, not in proposal) |
| 138 | `research/PHASE_6_4_LICENSE_AND_PROVENANCE_AUDIT.md` | 4736 | `fdd99d39581c9c15a5650e55f6ecdc7e7d3599d4e5cdbd92c1b5fec2fce760ee` | Untracked (pre-existing, not in proposal) |
| 139 | `research/PHASE_6_4_LINE_LEVEL_EVIDENCE_READINESS.md` | 3379 | `6cb63e650998361f1df3fdc8f4a0b88e889004e71e655cb7ab9b2ee5dcb31cb7` | Untracked (pre-existing, not in proposal) |
| 140 | `research/PHASE_6_4_PATH_NORMALIZATION_REPORT.md` | 4993 | `7feb2e6048fc6c03d4bec6b9f0223ebc86749079a488e2da77115d0003a47478` | Untracked (pre-existing, not in proposal) |
| 141 | `research/PHASE_6_4_REAL_CASE_READINESS_MATRIX.md` | 4265 | `e95baab2c9cac37a60d1bf1496b262c09f73e2929ae962d7e5d7d26d5fd99e30` | Untracked (pre-existing, not in proposal) |
| 142 | `research/PHASE_6_4_SANDBOX_SECURITY_VERIFICATION.md` | 6033 | `c4c47610274cbecca9dfe6d0fb2f27927ed113e2acfe6c8620f345b4cad7f77a` | Untracked (pre-existing, not in proposal) |
| 143 | `research/PHASE_6_5_BASELINE_COMPARISON.md` | 3268 | `0997f0cb19fcbeadabfa4ce345bc1a5397094fbbb1d1321fb069c31687e98e47` | Untracked (pre-existing, not in proposal) |
| 144 | `research/PHASE_6_5_ENGINE_EVALUATOR_SEPARATION_AUDIT.md` | 4244 | `4406a42ca4ea716b00262d3e83853af5186266d9274f68a7d617fbf48e2d958c` | Untracked (pre-existing, not in proposal) |
| 145 | `research/PHASE_6_5_FAILURE_ANALYSIS.md` | 3427 | `0fe89db17fd88ef302edcb8fe0b445f7f1616e614721c4b240a446c5562bdad1` | Untracked (pre-existing, not in proposal) |
| 146 | `research/PHASE_6_5_FINAL_REPORT.md` | 6210 | `9608844907ac87c9756758c1433efeeb19a4a129aa8827eb3de84abe4f1e4f82` | Untracked (pre-existing, not in proposal) |
| 147 | `research/PHASE_6_5_REAL_PROJECT_RESULTS.json` | 116405 | `1b86865164d13cad1ca75a22296f808d73a5b307b8faa8c162e21a0d529a3178` | Untracked (pre-existing, not in proposal) |
| 148 | `research/PHASE_6_5_STATIC_EVALUATION_PROTOCOL.md` | 4814 | `a03e84df44377094eccab4cecb0aedf55be39a2e444e3d9d03f17223f32cebfa` | Untracked (pre-existing, not in proposal) |
| 149 | `research/PHASE_6_6_BASELINE_COMPARISON.md` | 2922 | `60a60291d0577681aa115c148523310ea91b808daec6aa03e1fbeda0a6912780` | Untracked (pre-existing, not in proposal) |
| 150 | `research/PHASE_6_6_DEVELOPMENT_RESULTS.md` | 3376 | `4efc6fa739d0387be041bec85f7a931ad9e991be89f81e78b1b96b45f00c5c05` | Untracked (pre-existing, not in proposal) |
| 151 | `research/PHASE_6_6_EVIDENCE_MODEL.md` | 4137 | `5ced76f6200a67d6e127cee82bfe9f12420cf90d0b41da3f8078c5f35beab9a5` | Untracked (pre-existing, not in proposal) |
| 152 | `research/PHASE_6_6_FINAL_REPORT.md` | 5794 | `0971707c576c4fda5eb2259671a8682fae76093c02c71f10e796fc4bf6b49492` | Untracked (pre-existing, not in proposal) |
| 153 | `research/PHASE_6_6_HOLDOUT_RESULTS.json` | 65546 | `06a3ea363743359e4ad34c0cadc37dfa1c42c2c6b2afe7d998c3237ec802490a` | Untracked (pre-existing, not in proposal) |
| 154 | `research/PHASE_6_6_LEAKAGE_AND_GENERALIZATION_AUDIT.md` | 4933 | `a6ce5a3e87fbcbaca3ce53ae7fb09c0f57027526feb176c17470275950c7fc85` | Untracked (pre-existing, not in proposal) |
| 155 | `research/PHASE_6_6_STATIC_REASONING_DESIGN.md` | 5721 | `ad9cb260d77378aea37d26ee8a76e56890548284266ac5fe4b4e6f4d85ab2e5a` | Untracked (pre-existing, not in proposal) |
| 156 | `research/PHASE_6_7_CHALLENGE_RESULTS.json` | 36532 | `37174cbb9abb8a3734f401819e22786d8fd4bbc02a0611f6f2ebfe49ced32b10` | Untracked (pre-existing, not in proposal) |
| 157 | `research/PHASE_6_7_CROSS_FILE_REASONING_RESULTS.md` | 6378 | `9d0ab60fdacdba2b123474bd3d9f2d86ea3bb89f0e20cf8d65af37161a267dc4` | Untracked (pre-existing, not in proposal) |
| 158 | `research/PHASE_6_7_DATA_FLOW_DESIGN.md` | 5837 | `47bb1787e24098150c23c5cead946430278e02bcda4f5a02e49acc2370a344f8` | Untracked (pre-existing, not in proposal) |
| 159 | `research/PHASE_6_7_FAILURE_AND_LIMITATIONS.md` | 5338 | `c33553aca16798891ef27979dfc48d6e52b85f186269e0c5d6b249e28e5258b6` | Untracked (pre-existing, not in proposal) |
| 160 | `research/PHASE_6_7_FINAL_REPORT.md` | 5973 | `5e250a1a8f732431fb711c3d4807af6d8e06e0ad0521f22a508283f483e4a1a5` | Untracked (pre-existing, not in proposal) |
| 161 | `research/PHASE_6_7_PROGRAM_GRAPH_SCHEMA.md` | 5017 | `efa8eb10ed9393b548eb068c123fbb3bf567242b1f508a5724b331350890d6dd` | Untracked (pre-existing, not in proposal) |
| 162 | `research/PHASE_6_8_ADVERSARIAL_RESULTS.json` | 163563 | `83dd708595a7fb9c37c4fde8b3ff037e064e16d04081a01e65843d130fdd1ee2` | Untracked (pre-existing, not in proposal) |
| 163 | `research/PHASE_6_8_ARCHITECTURE_AUDIT.md` | 4285 | `8238d1677baebd5d309aaccf447e9925773b7f93b4e2283d21915a008b614083` | Untracked (pre-existing, not in proposal) |
| 164 | `research/PHASE_6_8_FALSE_POSITIVE_ANALYSIS.md` | 2549 | `d7d0940a6a405de1bfa47ad23e97452569fdab15175108471c4351ee0c87a98e` | Untracked (pre-existing, not in proposal) |
| 165 | `research/PHASE_6_8_FINAL_REPORT.md` | 2696 | `2891d5883f2bd481ce4eef142b09d3c2aa500c8c738b82d7fcc65ac27d331503` | Untracked (pre-existing, not in proposal) |
| 166 | `research/PHASE_6_8_PERFORMANCE_REPORT.md` | 1151 | `f1e4809a9096caffce7400eec48239f196ef37b83b784e9e09d4ba2eb81f0616` | Untracked (pre-existing, not in proposal) |
| 167 | `research/PHASE_6_8_REGRESSION_FIXES.md` | 2382 | `76c094d54b3c55064913d403a0b792c23d098f633042a76f79e914feb55951f1` | Untracked (pre-existing, not in proposal) |
| 168 | `research/PHASE_6_9_BENCHMARK_PROVENANCE.md` | 1860 | `a00d18911e521d40b8d9040950f02c90c24bf3761752221dba3197a125c4e732` | Untracked (pre-existing, not in proposal) |
| 169 | `research/PHASE_6_9_CAPABILITY_INVENTORY.md` | 1385 | `a97cf4cc3e1c7610d602da3341d34a9cb1524fcf7d09a428032091f010aec362` | Untracked (pre-existing, not in proposal) |
| 170 | `research/PHASE_6_9_CONFIDENCE_AND_EXPLANATION_AUDIT.md` | 558 | `d4e8537ad389c3c3178473966c7723ca07f4d4830b4e989dc98029d48245a19d` | Untracked (pre-existing, not in proposal) |
| 171 | `research/PHASE_6_9_EVALUATION_PROTOCOL.md` | 923 | `9c1ecd5d935edff41ce58575958532921db1c37e84ba0c4ce60ec02abe52cb4d` | Untracked (pre-existing, not in proposal) |
| 172 | `research/PHASE_6_9_FAILURE_ANALYSIS.md` | 938 | `55aeea49b5d89e10f807a602aee0daccfbc779a1bbe2bd60312f203ef331cab6` | Untracked (pre-existing, not in proposal) |
| 173 | `research/PHASE_6_9_FINAL_REPORT.md` | 1147 | `b6663a5e5056595b46e932e2c50a9a19cf5be7a673c959da5575d424d522498c` | Untracked (pre-existing, not in proposal) |
| 174 | `research/PHASE_6_9_RESULTS.json` | 512 | `76fd98e36445dca4fd3b7a37d4dc60554008a92d92d18f71ca5724cb87d52eed` | Untracked (pre-existing, not in proposal) |
| 175 | `research/PHASE_6_INTEGRATION_VALIDATION.md` | 3966 | `ecbd2683dadc5b1e102a7d9ce0c8cf2f0223c8c5a29408268c984dc1a0c59602` | Untracked (pre-existing, not in proposal) |
| 176 | `research/PHASE_6_REPRODUCIBILITY_REPORT.md` | 3244 | `34d78459d64919a5b3adea35b4d44dde8e1fd34b0834f80b7d249587f30be970` | Untracked (pre-existing, not in proposal) |
| 177 | `research/PHASE_6_SECURITY_VALIDATION.md` | 3114 | `0cbaa7fc20e48e795a04959914a399691c77ee0230c6fb951a2063dbabaff038` | Untracked (pre-existing, not in proposal) |
| 178 | `research/PHASE_7_0_BACKWARD_COMPATIBILITY.md` | 394 | `ef0c2de45a78c06beb6b85c3a52e5d5a94fe33e0c6334b339a927a7a8bc98e7a` | Untracked (pre-existing, not in proposal) |
| 179 | `research/PHASE_7_0_CHALLENGE_RESULTS.json` | 1763 | `4c28b39be7484892b1794187dcc1dac45aad52a3a993ff6b6b087af674cbe71b` | Untracked (pre-existing, not in proposal) |
| 180 | `research/PHASE_7_0_DEVELOPMENT_RESULTS.md` | 474 | `7f67e7fc7f3683e0a33da2a9433326dc3eb3b0b89ecb7f35708ecf3ae8c527d5` | Untracked (pre-existing, not in proposal) |
| 181 | `research/PHASE_7_0_DIAGNOSIS_ARCHITECTURE_AUDIT.md` | 1262 | `76ab4df87cfe0b185fbb0d476a32cba95eb4b7c236b020e839e4ca90f8ed7e68` | Untracked (pre-existing, not in proposal) |
| 182 | `research/PHASE_7_0_EVIDENCE_AND_HYPOTHESIS_MODEL.md` | 938 | `6681f351ad672a7da46731d4b1fd1e342cf06e78e8b1d60757a3fb4ea2bf794b` | Untracked (pre-existing, not in proposal) |
| 183 | `research/PHASE_7_0_EXPERIMENT_PLANNING_DESIGN.md` | 367 | `9405aecd35d7f83b813ddd4c1ce887899e962467cfa1a46ff8742d5c3199b5d1` | Untracked (pre-existing, not in proposal) |
| 184 | `research/PHASE_7_0_FINAL_REPORT.md` | 1257 | `9c787de80c7617f253b62743875bf354f11f46129a6ae639b3c55354d100aff4` | Untracked (pre-existing, not in proposal) |
| 185 | `research/PHASE_7_1_1_CHALLENGE_RESULTS.json` | 1211 | `6f82497c19183c5d2ace1650acec313ed637b8b4cb02c99058987791328228f5` | Untracked (pre-existing, not in proposal) |
| 186 | `research/PHASE_7_1_1_FINAL_REPORT.md` | 610 | `ac8f36084ab83fc867745869d9f08ed1e53dc508006a48ae10d0934356b19e1b` | Untracked (pre-existing, not in proposal) |
| 187 | `research/PHASE_7_1_1_IMPLEMENTATION_REPORT.md` | 904 | `30390eb7709b427f3f2764084af05cb34b7f336440e71729c0a01a88d439c595` | Untracked (pre-existing, not in proposal) |
| 188 | `research/PHASE_7_1_1_LEAKAGE_AUDIT.md` | 655 | `5afd5ed1adac6f213670f50abd26969ea214ac782964926799e8c11b8620eaca` | Untracked (pre-existing, not in proposal) |
| 189 | `research/PHASE_7_1_1_MATHEMATICAL_VALIDATION.md` | 981 | `c842fc2a108b76fff7f17dbfc3d71452a31941b85810aaf206a4ed40bc999bc4` | Untracked (pre-existing, not in proposal) |
| 190 | `research/PHASE_7_1_AUDIT_FINDINGS.json` | 2194 | `5bb69b2e91fe77f37f0c4ce151b79ef6de4abbe5b8d16e6a10ed403c582213ca` | Untracked (pre-existing, not in proposal) |
| 191 | `research/PHASE_7_1_CHALLENGE_RESULTS.json` | 1219 | `b69b955ff9107af5a8cdd7ef6dc029db63d61517c4c64c04e77989612f38a420` | Untracked (pre-existing, not in proposal) |
| 192 | `research/PHASE_7_1_CROSS_DOMAIN_RESULTS.md` | 364 | `0d8cca34a0c82101a4586241aa34f0d54d2b16304ddf262a6f07b9c38cea7a9b` | Untracked (pre-existing, not in proposal) |
| 193 | `research/PHASE_7_1_EXPERIMENT_MODEL.md` | 384 | `8e43b2c2cf7531b5a8caa9e28064ea5443772c61e08b47a349bc770e2fe7612e` | Untracked (pre-existing, not in proposal) |
| 194 | `research/PHASE_7_1_FAILURE_ANALYSIS.md` | 481 | `186757ab58c32c0029690e49eec1b328afaf34a75580911ab53f8354ace06f15` | Untracked (pre-existing, not in proposal) |
| 195 | `research/PHASE_7_1_FINAL_REPORT.md` | 770 | `de6aa6b5c8ccc907512036f85151f338d5da411b8f7c42369997b2924d09eaee` | Untracked (pre-existing, not in proposal) |
| 196 | `research/PHASE_7_1_HYPOTHESIS_COMPETITION_DESIGN.md` | 570 | `ea160963b135d00a062ef0727e7a81ef684d8173021ca9125f1e0308f6eea126` | Untracked (pre-existing, not in proposal) |
| 197 | `research/PHASE_7_1_INDEPENDENT_AUDIT.md` | 2915 | `c5e157016b9889f9a4e21d3a3fd13fa51abc749a787d37da7cbe89985bb308ae` | Untracked (pre-existing, not in proposal) |
| 198 | `research/PHASE_7_1_SELECTION_ALGORITHMS.md` | 418 | `0476b1ff421780a2a307adaa84eee01d10c6fcc030ab67b6c0af6cbf80dd2795` | Untracked (pre-existing, not in proposal) |
| 199 | `research/PHASE_7_2_1_BASELINE_FAIRNESS_AUDIT.md` | 514 | `222053e8b60fb1c4b7dd4ca349aaefed3fb06896c1e28ebeeb40d0a3c9abbec1` | Untracked (pre-existing, not in proposal) |
| 200 | `research/PHASE_7_2_1_DOMAIN_INTEGRATION_AUDIT.md` | 559 | `8cc153bfd5cdf6db3e8c2ca68cd813fa905d4075bfc628b683485f6c483df2f0` | Untracked (pre-existing, not in proposal) |
| 201 | `research/PHASE_7_2_1_EVIDENCE_PROVENANCE_AUDIT.md` | 846 | `db94f3a8b843ab068b2b882fcb0c04ba425cea50cb2118b1572f74d61105d18d` | Untracked (pre-existing, not in proposal) |
| 202 | `research/PHASE_7_2_1_FINAL_REPORT.md` | 948 | `862fb1f753f128d8f394f035561bd64c2d2b16f3fb8e36559e11fac67b06d776` | Untracked (pre-existing, not in proposal) |
| 203 | `research/PHASE_7_2_1_IMPLEMENTATION_REPORT.md` | 737 | `2741f936d258f55307a264e042118bc372f6d6ce4f86dc95a0facdb1c743fb21` | Untracked (pre-existing, not in proposal) |
| 204 | `research/PHASE_7_2_1_LEAKAGE_AUDIT.md` | 390 | `21b8b412b6ea4dcf9f687302fa44e36e07a47239b837ada30e1b4410d482b50f` | Untracked (pre-existing, not in proposal) |
| 205 | `research/PHASE_7_2_1_MULTI_CASE_RESULTS.md` | 848 | `74cc05f78e47ef96510bf620e9a49c3c271aa96f5818f3671dd314bd08c90ab7` | Untracked (pre-existing, not in proposal) |
| 206 | `research/PHASE_7_2_ADAPTIVE_VALIDATION.md` | 665 | `6bf0ebfa06b81c4111fe2c89c647ec0b36ae19ad6ec8e28931a6eb320b075b7b` | Untracked (pre-existing, not in proposal) |
| 207 | `research/PHASE_7_2_BASELINE_COMPARISON.md` | 528 | `c2493988c3727ea1f241dd6e55ee13d5ef16d1ae3e1c003ae512fb3137cc28f7` | Untracked (pre-existing, not in proposal) |
| 208 | `research/PHASE_7_2_FINAL_REPORT.md` | 521 | `f1a116e5089d41a2706ea80c7c54691c0eb194d5378990bc817a6f3945b97bb6` | Untracked (pre-existing, not in proposal) |
| 209 | `research/PHASE_7_2_IMPLEMENTATION_REPORT.md` | 644 | `3a201261bd915a76110f86669c67e0dc3596bf4e395ac9bfbb855a0576453a2e` | Untracked (pre-existing, not in proposal) |
| 210 | `research/PHASE_7_2_INDEPENDENT_AUDIT.md` | 3697 | `69c994ab64b1284598c565e872dea35139d11a44a88936cf3a9e3f4925a0568e` | Untracked (pre-existing, not in proposal) |
| 211 | `research/PHASE_7_2_LEAKAGE_AUDIT.md` | 300 | `dfc0f1a5ba58cb23564d7e30bdbf0ce9ee27f0756ea0e57ebfbdd2648f515c28` | Untracked (pre-existing, not in proposal) |
| 212 | `research/PHASE_7_3_10_ARCHITECTURE_COMPARISON.md` | 3726 | `27aa2619702ed9a3ecb64f713391ac1501b65719f31119761dda176a64ff3b0a` | Untracked (pre-existing, not in proposal) |
| 213 | `research/PHASE_7_3_10_ENVIRONMENT_CAPABILITY_AUDIT.md` | 4754 | `8fac47a7fc0e02a88ae975491268f6c7a74f0257d2051bbd7f2b8b7d444b518d` | Untracked (pre-existing, not in proposal) |
| 214 | `research/PHASE_7_3_10_FINAL_REPORT.md` | 2334 | `8dfa9eced26e8804399fd2b479e1889020c483aa9179fa208b01ed6f04ab144f` | Untracked (pre-existing, not in proposal) |
| 215 | `research/PHASE_7_3_10_HOST_ACCESS_ISOLATION_AUDIT.md` | 4570 | `fea1f32885809338999699f7d672c52e3db10414796f9561108e5201fa03f8c2` | Untracked (pre-existing, not in proposal) |
| 216 | `research/PHASE_7_3_10_IMPLEMENTATION_ROADMAP.md` | 1894 | `a1e78253daa509e4a64c280f1b461a78f1b018e0f30773d665bf899aa089a4b4` | Untracked (pre-existing, not in proposal) |
| 217 | `research/PHASE_7_3_10_INDEPENDENT_SECURITY_AUDIT.md` | 1862 | `ef232e7525ef3f55c231ccdda19bef143d40ab4eb586bd03ebe651938c55e68b` | Untracked (pre-existing, not in proposal) |
| 218 | `research/PHASE_7_3_10_ISOLATION_REQUIREMENTS.md` | 1799 | `b53bc4018535fde8710a3215726c6688e66314bb6d6904b079af573679a1a717` | Untracked (pre-existing, not in proposal) |
| 219 | `research/PHASE_7_3_10_NETWORK_ISOLATION_AUDIT.md` | 3324 | `3b07ee7fbd2b981fbd4af512d15d080cd32f6f1713f1a1a63cd0c63d7dbf14dd` | Untracked (pre-existing, not in proposal) |
| 220 | `research/PHASE_7_3_10_RECOMMENDED_ARCHITECTURE.md` | 2610 | `502d1d4928b1d99c1ba14612644c5ea862477dfc78f9e495f9fbd6dcfcf5c7de` | Untracked (pre-existing, not in proposal) |
| 221 | `research/PHASE_7_3_10_SECURITY_VERIFICATION.md` | 3522 | `caed678c4cc54e58f984db0bde6fdcb4c9c1d6ec63f099b18a0a05cec2cb9d5e` | Untracked (pre-existing, not in proposal) |
| 222 | `research/PHASE_7_3_10_THREAT_MODEL.md` | 4247 | `6e944c87622eddf4ae99a3b70bf68d68f35a96059358ed1fbb53d4ba1cf26efc` | Untracked (pre-existing, not in proposal) |
| 223 | `research/PHASE_7_3_10_USER_AND_PERMISSION_AUDIT.md` | 4274 | `6e9dbd7b538fbbffe1822381f9c69efdbe6d54c5941e1a855b87452538d1a27d` | Untracked (pre-existing, not in proposal) |
| 224 | `research/PHASE_7_3_10_WSL2_CONFIGURATION_AUDIT.md` | 3542 | `c97121150389948e25a22a5b8bef9be147d29f49b8ba52febf1b703908d85cef` | Untracked (pre-existing, not in proposal) |
| 225 | `research/PHASE_7_3_11_DEDICATED_DISTRO_PLAN.md` | 3040 | `19b5e8e77099c2f6c6293d95e4e74d4ea4c6bb1cb11589d5cbce2e03fc2aadbb` | Untracked (pre-existing, not in proposal) |
| 226 | `research/PHASE_7_3_11_DEVICE_EXPOSURE_AUDIT.md` | 2440 | `8f4436126e5e212378070c18129c3f90c0141107abee7b6ae67e5888f527c9f7` | Untracked (pre-existing, not in proposal) |
| 227 | `research/PHASE_7_3_11_FINAL_REPORT.md` | 1907 | `9070798280cb468fe137a786cc9ec45d2bb25366456358993781236e36636a2d` | Untracked (pre-existing, not in proposal) |
| 228 | `research/PHASE_7_3_11_GLOBAL_NETWORK_IMPACT.md` | 1676 | `d14a35eee787d781b3d9c6032f88e3c1f846bc72fe885b0d7e824c67f9fe3f38` | Untracked (pre-existing, not in proposal) |
| 229 | `research/PHASE_7_3_11_HOST_INTERFACE_AUDIT.md` | 3146 | `b810168d9b66eedd8f835a53c14808de23f9716fc4c8358c6764a04b1dc1781f` | Untracked (pre-existing, not in proposal) |
| 230 | `research/PHASE_7_3_11_INDEPENDENT_SECURITY_AUDIT.md` | 2348 | `718a3e9414871be2eb5cb3e15c9719a7191ac5aadf42659058d6eafb1d63c755` | Untracked (pre-existing, not in proposal) |
| 231 | `research/PHASE_7_3_11_INTEROP_AUDIT.md` | 2674 | `86ead2a8e9aba4cddee28b697ab5620d8d92d021053664fce28d9287642d3341` | Untracked (pre-existing, not in proposal) |
| 232 | `research/PHASE_7_3_12_DISTRIBUTION_CREATION.md` | 1764 | `6535378f7969d8120cb4c5f8eb600a854899f6e30135f2db54123cd3d3f1ec6e` | Untracked (pre-existing, not in proposal) |
| 233 | `research/PHASE_7_3_12_EXECUTION_USER_AUDIT.md` | 2155 | `3e1d445ee5448bef023d2c5ad36d40021eae574bffe9ddab95bbb9d217a10452` | Untracked (pre-existing, not in proposal) |
| 234 | `research/PHASE_7_3_12_FILESYSTEM_AND_DEVICE_AUDIT.md` | 2549 | `eee4ff47438632f369ed09adc7abae87782d6f4da79b0a693870be2f6056a253` | Untracked (pre-existing, not in proposal) |
| 235 | `research/PHASE_7_3_12_FINAL_REPORT.md` | 2111 | `1ccf1a41954605422d7f18ba00d5ceae69ec2b4e5eac03efc8880f06a42e468d` | Untracked (pre-existing, not in proposal) |
| 236 | `research/PHASE_7_3_12_INDEPENDENT_SECURITY_AUDIT.md` | 1994 | `5dd7b6a7a8fe4e56c03fff6c8a8c3d393fcda1b831c3512ea595886e3627b719` | Untracked (pre-existing, not in proposal) |
| 237 | `research/PHASE_7_3_12_NETWORK_ISOLATION_AUDIT.md` | 2188 | `29543211b832dc15f86efe61d4c790766d2bc42a0a1be7e784ef5dc7f85b1292` | Untracked (pre-existing, not in proposal) |
| 238 | `research/PHASE_7_3_12_RESTART_PERSISTENCE_AUDIT.md` | 825 | `ca5d7761f3b5f170af6c3e5c222a38d85b2ebe6d4a8e3714a1592155c1bf2fa3` | Untracked (pre-existing, not in proposal) |
| 239 | `research/PHASE_7_3_12_ROOTFS_PROVENANCE.md` | 1751 | `d6f25883fe7516e0a1ff5acce73cf8a31fe40eb2e9b07dcda28e5b0cb0d0e4fb` | Untracked (pre-existing, not in proposal) |
| 240 | `research/PHASE_7_3_13_DEVICE_RESTRICTION_AUDIT.md` | 3027 | `d85939ce98ea49f9c99f9f6eb0643112ad122058032dd1d216eacffa53fe1328` | Untracked (pre-existing, not in proposal) |
| 241 | `research/PHASE_7_3_13_FAILURE_CLEANUP_AUDIT.md` | 3665 | `4914b994c29fd5159b702d3897a7fed8ea43a71722840b82ea1ef31ebf0eedae` | Untracked (pre-existing, not in proposal) |
| 242 | `research/PHASE_7_3_13_FINAL_REPORT.md` | 5488 | `d39ada1ed8d57167209276d0ca0bdbb70b67b08672fb7e4047884055820cd8ff` | Untracked (pre-existing, not in proposal) |
| 243 | `research/PHASE_7_3_13_HOST_DRIVER_EXPOSURE_AUDIT.md` | 3118 | `cf7fd5abb7c2a6ad9d448d2c326b72b3b4958c918cd5add911573f102ac2fdf7` | Untracked (pre-existing, not in proposal) |
| 244 | `research/PHASE_7_3_13_NETWORK_ISOLATION_AUDIT.md` | 3281 | `d6275e791d7bfea51daec7ada286114ce96bf68d79bd2f413cd0eecdfc34f779` | Untracked (pre-existing, not in proposal) |
| 245 | `research/PHASE_7_3_13_RECREATION_PERSISTENCE_AUDIT.md` | 2928 | `ba667ccacce0a91cf5c863d4945147d4f02f74c04689cc0b94ce137f5aad2ff3` | Untracked (pre-existing, not in proposal) |
| 246 | `research/PHASE_7_3_13_WSLINTEROP_AUDIT.md` | 3301 | `c350ea5d927fba18ff18ddbd02a32a42e11098c4dcc5fd5909b6965607861f6a` | Untracked (pre-existing, not in proposal) |
| 247 | `research/PHASE_7_3_14_FAIL_CLOSED_TRUST_MODEL.md` | 5199 | `9dcabb9b65f8f3203ac6cfd0304763f9b2e10ee4357254977bf4602647815234` | Untracked (pre-existing, not in proposal) |
| 248 | `research/PHASE_7_3_14_FINAL_REPORT.md` | 6073 | `b669e3d8936d9430dc5778d2109f037e50e44fe87d4760c38d4df5a40e25d452` | Untracked (pre-existing, not in proposal) |
| 249 | `research/PHASE_7_3_14_LIFECYCLE_AND_RECOVERY_DESIGN.md` | 5706 | `21ce879805ef0c726a95cfb61d7b09fad7c3238232f31a91c9d40496027e4cef` | Untracked (pre-existing, not in proposal) |
| 250 | `research/PHASE_7_3_14_RUNTIME_VERIFICATION_DESIGN.md` | 6334 | `f9a08146b8ccbb8d2cd52704223ae0fe95df77aa3fea4ac52e7929f96087d385` | Untracked (pre-existing, not in proposal) |
| 251 | `research/PHASE_7_3_14_SECURE_BOOTSTRAP_AUDIT.md` | 5695 | `c2154671fec3bad73d03eef0737e6eab71d61ab778f29034fd6310167401ba60` | Untracked (pre-existing, not in proposal) |
| 252 | `research/PHASE_7_3_14_SECURITY_MANIFEST_DESIGN.md` | 6050 | `4101f8fe93d90fbde74946b53d17c914a62e891bfd9d7f3178c12aec640d267c` | Untracked (pre-existing, not in proposal) |
| 253 | `research/PHASE_7_3_14_TAMPER_DETECTION_AUDIT.md` | 4326 | `e24acf69a39258a8c0b7d473c8e663e12ab4f14ba0e984fccb9cc22cf74866b3` | Untracked (pre-existing, not in proposal) |
| 254 | `research/PHASE_7_3_14_WSL2_LIMITATIONS_AND_THREAT_MODEL.md` | 5905 | `6187880d4a9576b6775ed50ee148089b2c4c946988777cdd3f509f5077284319` | Untracked (pre-existing, not in proposal) |
| 255 | `research/PHASE_7_3_15_FINAL_REPORT.md` | 4795 | `6e44b237b96a1f639d7ebb438bd150c540aae1c7267f63f45a4c210545a6b7c2` | Untracked (pre-existing, not in proposal) |
| 256 | `research/PHASE_7_3_15_IMPLEMENTATION_REPORT.md` | 5857 | `4c2afcbe6c6aaa94a99c3bad116fe5c8d117a9f58b3114d23eb89337f90c10fb` | Untracked (pre-existing, not in proposal) |
| 257 | `research/PHASE_7_3_15_INDEPENDENT_VALIDATION_REPORT.md` | 2916 | `8a5660920dab542918babf16e153b8fd4ba34fc4a6ebb9d483b00f2751efdcb6` | Untracked (pre-existing, not in proposal) |
| 258 | `research/PHASE_7_3_15_LIMITATIONS_AND_RESIDUAL_RISKS.md` | 3691 | `219b4298f63c2ed9eca25dda3df753c21def9b2538e9a39aefe44570f3b629ba` | Untracked (pre-existing, not in proposal) |
| 259 | `research/PHASE_7_3_15_SECURITY_AUDIT.md` | 5158 | `9f7cf534a2794a9b595d49c7852862ea654bdd2237fed1f8d0343c6ebdfd7397` | Untracked (pre-existing, not in proposal) |
| 260 | `research/PHASE_7_3_15_TEST_REPORT.md` | 4472 | `1d0e9ebea8526319c61bf6e84a56b6cd25dc3d22fbe0da79dddeba994dbaee10` | Untracked (pre-existing, not in proposal) |
| 261 | `research/PHASE_7_3_1_ACQUISITION_REPORT.md` | 430 | `404669d4d4125b05295d41b5ffeef660c8b4c8edfbf2e68c3902faaf3b18e962` | Untracked (pre-existing, not in proposal) |
| 262 | `research/PHASE_7_3_1_BENCHMARK_RESULTS.md` | 380 | `6d83ff58bf9fd7573cb9155e8030b41fc75f7bca4a6eca46f2ca633352ffe94c` | Untracked (pre-existing, not in proposal) |
| 263 | `research/PHASE_7_3_1_BENCHMARK_SURVEY.md` | 742 | `b773fded20094c776c8b58648d0fe757cddb7efa7b27fa271173f735214f1179` | Untracked (pre-existing, not in proposal) |
| 264 | `research/PHASE_7_3_1_BLIND_EVALUATION_PROTOCOL.md` | 510 | `c15a7db2b82a9b2ef8024e4553b339a449421b046f8a4982650d16e39e1cbf4a` | Untracked (pre-existing, not in proposal) |
| 265 | `research/PHASE_7_3_1_FINAL_REPORT.md` | 1029 | `61637decd1b06f44e896f68d8d702c129b3cf58783074f38df6056c934572f03` | Untracked (pre-existing, not in proposal) |
| 266 | `research/PHASE_7_3_1_LEAKAGE_AUDIT.md` | 489 | `f53e05ff8a3b6a8b7982dda51f3b33767b28304cc9672a3314ff3e4e1cec9ec2` | Untracked (pre-existing, not in proposal) |
| 267 | `research/PHASE_7_3_1_LICENSE_AND_PROVENANCE_AUDIT.md` | 524 | `bfc3b51d5279a83e4ae9121b5b6fc0cf8b9857b053bb20740c6efc8fd2da9182` | Untracked (pre-existing, not in proposal) |
| 268 | `research/PHASE_7_3_1_LIMITATIONS.md` | 334 | `f5d82b28d09828dd15e0e8a3fb9a8cb1686ce9298f2639e202d00f25709dd320` | Untracked (pre-existing, not in proposal) |
| 269 | `research/PHASE_7_3_2_ADAPTER_DESIGN.md` | 5369 | `1c580d625ca1bb626a951de93f9501ab93791afa93cce643c51e8cb5a99bead1` | Untracked (pre-existing, not in proposal) |
| 270 | `research/PHASE_7_3_2_ARCHITECTURE_COMPATIBILITY.md` | 7378 | `c293891279e5a1d39ae84ed348eab713a18c53bdd0a18c30d33f138db170fb09` | Untracked (pre-existing, not in proposal) |
| 271 | `research/PHASE_7_3_2_BENCHMARK_COMPARISON.md` | 7028 | `1db34fe58ee29fb3f7039ac1a02e542c2100563520ea7dab5c44ea683c7b486e` | Untracked (pre-existing, not in proposal) |
| 272 | `research/PHASE_7_3_2_FINAL_REPORT.md` | 4143 | `0639e1ab8054b49c38090e87b67f9abc628b54ea571add8fae067fd3cc4df6c4` | Untracked (pre-existing, not in proposal) |
| 273 | `research/PHASE_7_3_2_LICENSE_PROVENANCE_AUDIT.md` | 4739 | `9042048c59e0d859b707381eff65f6b4ff330243521941c0c45511786ae34e93` | Untracked (pre-existing, not in proposal) |
| 274 | `research/PHASE_7_3_2_SANDBOX_READINESS_AUDIT.md` | 5950 | `405eb346fdbdbbabaa54f3ef52d63a1b2717689631dc8af9785c8dfac5792033` | Untracked (pre-existing, not in proposal) |
| 275 | `research/PHASE_7_3_3_ADAPTER_IMPLEMENTATION.md` | 5156 | `a4654ee3a48896dac7f7ae0a59ddc9b78562a6d00b5268d1daa75e1cff0069e3` | Untracked (pre-existing, not in proposal) |
| 276 | `research/PHASE_7_3_3_FINAL_REPORT.md` | 2107 | `f409ce4258882c8ea8b2b1c6a7d14c81743937bad8aafc7a26a0575fef5f6005` | Untracked (pre-existing, not in proposal) |
| 277 | `research/PHASE_7_3_3_LEAKAGE_AUDIT.md` | 2679 | `8cec9b37cd475fa1b3333c4625adea1f6c1d11232d598150a3e82d5fc2ef6a91` | Untracked (pre-existing, not in proposal) |
| 278 | `research/PHASE_7_3_3_PROVENANCE_AND_LIMITATIONS.md` | 2171 | `bdce0af694667ae36d75f20bdc7bf9c191dff883c546d2688d6a5e03a3e18363` | Untracked (pre-existing, not in proposal) |
| 279 | `research/PHASE_7_3_3_TEST_RESULTS.md` | 1930 | `28f184feb6775f75563372f7d11b134f37b902bfeba69b68039bef1e3d36ed86` | Untracked (pre-existing, not in proposal) |
| 280 | `research/PHASE_7_3_4_FINAL_REPORT.md` | 2841 | `e7050b19f3de8c62db06517091cd761893456853d71166ff92501cfe3ff4763f` | Untracked (pre-existing, not in proposal) |
| 281 | `research/PHASE_7_3_4_RUNTIME_VERIFICATION.md` | 5794 | `199bc7949cddf10ec37c7b93ba4e63e805c38108880289926e58b9e80a2c5181` | Untracked (pre-existing, not in proposal) |
| 282 | `research/PHASE_7_3_4_SANDBOX_ARCHITECTURE_AUDIT.md` | 5662 | `f5decc7f1f7df5047cda2d2204a5eace7bce86a0b50cb222268a422c0ed69361` | Untracked (pre-existing, not in proposal) |
| 283 | `research/PHASE_7_3_4_SECURITY_FIXES.md` | 2569 | `802d64f4f176397d13666a7a96f3095bf07ac54fd72aa147d224ed6b61d4231f` | Untracked (pre-existing, not in proposal) |
| 284 | `research/PHASE_7_3_4_TEST_RESULTS.md` | 2098 | `f4b6ff717525af8efe63ce0feaed0863016adcbee8600ea95b6cac14ffe46996` | Untracked (pre-existing, not in proposal) |
| 285 | `research/PHASE_7_3_4_THREAT_MODEL.md` | 4513 | `e38da9cd02c135959837d0554b37d8e82aa367d3926f1f621f9ac229d959ee86` | Untracked (pre-existing, not in proposal) |
| 286 | `research/PHASE_7_3_5_ARCHITECTURE_DESIGN.md` | 1933 | `fb9458bd43e9a3c996f6edb17e106d912bf74c7b4a26540f314e1088aa47e1f9` | Untracked (pre-existing, not in proposal) |
| 287 | `research/PHASE_7_3_5_FINAL_REPORT.md` | 1222 | `79cc150430fd8fbffd316ed598521b5a94fe84bc08fa73a1051c34ebb420b4d6` | Untracked (pre-existing, not in proposal) |
| 288 | `research/PHASE_7_3_5_INDEPENDENT_AUDIT.md` | 1201 | `31aa721b623e0ea3ab408668566d75fafdecd56d3f6f2f4786121f3707d798fe` | Untracked (pre-existing, not in proposal) |
| 289 | `research/PHASE_7_3_5_RUNTIME_INTEGRATION_AUDIT.md` | 1252 | `a58b8d318d9457bdfddf51b2cd33d3b79a4bbeea2aebd1703c52110996359540` | Untracked (pre-existing, not in proposal) |
| 290 | `research/PHASE_7_3_5_SECURITY_VERIFICATION.md` | 2224 | `c043ca4bbb22177f7ab9ee787520d5cd12ca12b79534841d18df1fd7bef43220` | Untracked (pre-existing, not in proposal) |
| 291 | `research/PHASE_7_3_5_TEST_RESULTS.md` | 1722 | `9de591db09f7c8978ca31fa42a703633081a656070868fecb37544c431b47f08` | Untracked (pre-existing, not in proposal) |
| 292 | `research/PHASE_7_3_5_THREAT_MODEL_UPDATE.md` | 770 | `4a00a65689c79c8f5c7f63a9fb8f15f57b4bd3df0f5c4d568c97d2f43ff3d0db` | Untracked (pre-existing, not in proposal) |
| 293 | `research/PHASE_7_3_6_ARCHITECTURE_REMEDIATION.md` | 2846 | `53e8db3405a8f23b359c7a2c5c9fcf0470bd2cd40745ff75a9ad31a97e5ac0b7` | Untracked (pre-existing, not in proposal) |
| 294 | `research/PHASE_7_3_6_FILESYSTEM_SECURITY_AUDIT.md` | 1172 | `a10bfb9c5e89054de2d7b2847a8ea5cf86d1f419e05f5d11255402741f970d92` | Untracked (pre-existing, not in proposal) |
| 295 | `research/PHASE_7_3_6_FINAL_REPORT.md` | 1461 | `8b427efb1d9ce2a4a678b68eb02127ce1c9a6c5edb8976ef5899e433e9d11328` | Untracked (pre-existing, not in proposal) |
| 296 | `research/PHASE_7_3_6_INDEPENDENT_AUDIT.md` | 1639 | `c77685779fa30336709539e5114e742193155d21317d269d145806acc3db726a` | Untracked (pre-existing, not in proposal) |
| 297 | `research/PHASE_7_3_6_POLICY_ENFORCEMENT_AUDIT.md` | 1272 | `cb4347cdeb3b1572d93ae73b1581bc3a5fb83f4d0bf351917b61b268e4faa647` | Untracked (pre-existing, not in proposal) |
| 298 | `research/PHASE_7_3_6_RUNTIME_SECURITY_VERIFICATION.md` | 1477 | `2e5890423ccea9ecd2d89f0d00df15f0c064b8b6faa87314cd14e047a7f9c62f` | Untracked (pre-existing, not in proposal) |
| 299 | `research/PHASE_7_3_6_TEST_RESULTS.md` | 1721 | `e6a2d7a2fed1618b0afe9d46180a9de31c73ba0554d3a034eafe53efdae685c2` | Untracked (pre-existing, not in proposal) |
| 300 | `research/PHASE_7_3_6_WSL_BRIDGE_THREAT_ANALYSIS.md` | 1697 | `04a45bb29dedd1aa57e0dacfc7c7f39ab82b735597534629f7a196bbb8f55616` | Untracked (pre-existing, not in proposal) |
| 301 | `research/PHASE_7_3_7_FINAL_REPORT.md` | 865 | `fec2b6eab35ae0372d9d7210ec3b81b45e7fe84e7130e71a34aff130908b6f92` | Untracked (pre-existing, not in proposal) |
| 302 | `research/PHASE_7_3_7_HOST_THREAT_MODEL.md` | 1678 | `a7bbbfb4027f1308501dea5db31d5f879ff0556e980f076620edc6c42da5f1cf` | Untracked (pre-existing, not in proposal) |
| 303 | `research/PHASE_7_3_7_IMAGE_INTEGRITY_AUDIT.md` | 1215 | `c12ed17894571828f3d58cbc7e1eebb9bdc5c63da1807f93b0a375a7b785a9dd` | Untracked (pre-existing, not in proposal) |
| 304 | `research/PHASE_7_3_7_INDEPENDENT_AUDIT.md` | 816 | `bc0ab660899a9bcec28f9a886b58dbc151e43ddc167633f969d8a1376aba3f7e` | Untracked (pre-existing, not in proposal) |
| 305 | `research/PHASE_7_3_7_ISOLATION_REPORT_AUDIT.md` | 936 | `dfebe3ca8db96870786324f19c56b7ccb6d9ea1f8965e73cab2e7cc17cde349e` | Untracked (pre-existing, not in proposal) |
| 306 | `research/PHASE_7_3_7_POLICY_BYPASS_AUDIT.md` | 1143 | `e7e567257a3f0e36b63c7b56f9f2a0f75e9535c3f5a43cc8a60174f129b2a4ea` | Untracked (pre-existing, not in proposal) |
| 307 | `research/PHASE_7_3_7_RUNTIME_VERIFICATION.md` | 873 | `e91391a450e7989bfb1bdd1d724db76fec68aedb8a334f3f1b6d99c746d58145` | Untracked (pre-existing, not in proposal) |
| 308 | `research/PHASE_7_3_7_TEST_RESULTS.md` | 890 | `a306348415d659f49a669fa0bcc8f264d7f1b19dc67e1155d3eaa890a7b4d873` | Untracked (pre-existing, not in proposal) |
| 309 | `research/PHASE_7_3_7_WSL_AND_PRIVILEGE_AUDIT.md` | 950 | `955e24cac2f7c73e7497f0cc9f1041e58dc818c65af2a1df2ee4464c145f7b29` | Untracked (pre-existing, not in proposal) |
| 310 | `research/PHASE_7_3_8_ARCHITECTURE_COMPARISON.md` | 1894 | `bff2970cb9a20c77a14722af593f805b47647f057c7281bcbb4607569a312518` | Untracked (pre-existing, not in proposal) |
| 311 | `research/PHASE_7_3_8_EXECUTION_POLICY_AUDIT.md` | 1254 | `a66d69f1ea92931f1991097aa331199a8c3a6a8347f9adda71f7b129d87b89f1` | Untracked (pre-existing, not in proposal) |
| 312 | `research/PHASE_7_3_8_FINAL_REPORT.md` | 888 | `c71ccb959fd929bb70e809d97a42776cff1946ba9e1cb4522cb67a949f05ed88` | Untracked (pre-existing, not in proposal) |
| 313 | `research/PHASE_7_3_8_IMAGE_INTEGRITY_AUDIT.md` | 1672 | `4fa0f17a8caa26c61e14e22e43b6d42c72fea1afe3abf34130c70c954e931a06` | Untracked (pre-existing, not in proposal) |
| 314 | `research/PHASE_7_3_8_INDEPENDENT_AUDIT.md` | 1155 | `96c3900c44bb6fe33e0677f3bfdd567b8e1168de186e6f85e4c3de2338819b98` | Untracked (pre-existing, not in proposal) |
| 315 | `research/PHASE_7_3_8_PRIVILEGED_RUNTIME_AUDIT.md` | 1763 | `0c0c665e88f66314fc31218aca3414c4f789add51454639820820d1060be1975` | Untracked (pre-existing, not in proposal) |
| 316 | `research/PHASE_7_3_8_RUNTIME_VERIFICATION.md` | 2757 | `4e16f5216936348e452f425d1f657fc5a5a2b5de21f3d6e913e065fd527f9e7e` | Untracked (pre-existing, not in proposal) |
| 317 | `research/PHASE_7_3_8_SECURITY_TEST_RESULTS.md` | 1790 | `c3a2da704a66c5f491f798b69aa64382414257a5f0e011161002604cc9ed1aaf` | Untracked (pre-existing, not in proposal) |
| 318 | `research/PHASE_7_3_8_TRUST_BOUNDARY_ARCHITECTURE.md` | 3378 | `03c80ab06c9607418575ef641aec5b6b616151dda3b8adc8b0e2d48c1ad40740` | Untracked (pre-existing, not in proposal) |
| 319 | `research/PHASE_7_3_9_DIRECT_DOCKER_PRIVILEGE_AUDIT.md` | 2739 | `ea4fe5fc7104b779faef12a167b7ce132a239a2fa441246ca4e62fb15d6e7769` | Untracked (pre-existing, not in proposal) |
| 320 | `research/PHASE_7_3_9_EXECUTION_BOUNDARY_IMPLEMENTATION.md` | 1887 | `6c7fcb2b31a90d32549aa3843019f2d306c82db9549526bba8ce8e2fc97c0755` | Untracked (pre-existing, not in proposal) |
| 321 | `research/PHASE_7_3_9_FINAL_REPORT.md` | 929 | `3c804c536b1dd0c02e59cd2457b8118cb30b4fefef53114a3aa08cf33b4b63c5` | Untracked (pre-existing, not in proposal) |
| 322 | `research/PHASE_7_3_9_HOST_ISOLATION_ARCHITECTURE.md` | 2885 | `fc98ec3852b5f3f007b92e9e99513f3b2910ac855cd6f4cb62c2fee2b5ddd02a` | Untracked (pre-existing, not in proposal) |
| 323 | `research/PHASE_7_3_9_IMAGE_INTEGRITY_AUDIT.md` | 1180 | `dc86cd716382d85171ff0688875eaa8af603b73423cc3e982b5ed7122e5c543b` | Untracked (pre-existing, not in proposal) |
| 324 | `research/PHASE_7_3_9_INDEPENDENT_AUDIT.md` | 1248 | `fd9205681e4ec33cdf413b253bda055e74862f30739339e8e4825711bf88e1ff` | Untracked (pre-existing, not in proposal) |
| 325 | `research/PHASE_7_3_9_POLICY_TEST_REFACTOR.md` | 2769 | `8f43cc30587e7ed52360ffb952d0df4d133316124f1b8de06585170f3288dabe` | Untracked (pre-existing, not in proposal) |
| 326 | `research/PHASE_7_3_9_SECURITY_VERIFICATION.md` | 1240 | `6879e94a617994591c30c9d1804c4e046eada3ec4bea74923dacb07b63ca08f3` | Untracked (pre-existing, not in proposal) |
| 327 | `research/PHASE_7_3_9_TEST_RESULTS.md` | 1040 | `5d130e4577094ccf38875c512846a2d8982c3909ab3c93a80d6fbd648e73a648` | Untracked (pre-existing, not in proposal) |
| 328 | `research/PHASE_7_3_CROSS_DOMAIN_GENERALIZATION.md` | 940 | `8d18905d474c715de521e409d781a8f2609bc2751ae9243ffa12997727587af7` | Untracked (pre-existing, not in proposal) |
| 329 | `research/PHASE_7_3_DATASET_PROVENANCE.md` | 1105 | `5a97ca481d7bb20674ef932974254d1810d54930cbf1c3804039d72bad502160` | Untracked (pre-existing, not in proposal) |
| 330 | `research/PHASE_7_3_EVALUATION_PROTOCOL.md` | 751 | `20b4d8a67b79f85fe9ff2aee23bd21f086299ebf496ae198c8678a41074860f4` | Untracked (pre-existing, not in proposal) |
| 331 | `research/PHASE_7_3_FINAL_REPORT.md` | 1085 | `0141960350f4e5409ab37ba589d9252a42f2d7d4b4356289b621dc2278698891` | Untracked (pre-existing, not in proposal) |
| 332 | `research/PHASE_7_3_LEAKAGE_AND_SECURITY_AUDIT.md` | 446 | `4567cabe9db6c5476a6ee8e023ed7ad801f3a4bd51c9c82dc9c3eefd68457f5f` | Untracked (pre-existing, not in proposal) |
| 333 | `research/PHASE_7_3_LIMITATIONS.md` | 396 | `ad691d46c64ff1a5e033bd59a31920469520bce866acaff91d70ead8304a12b8` | Untracked (pre-existing, not in proposal) |
| 334 | `research/PHASE_7_3_MULTI_SEED_ANALYSIS.md` | 912 | `10cc9714c8b344c443da29a1da8cd97d10b4877d734d4b1b9de1c3485f90ab2d` | Untracked (pre-existing, not in proposal) |
| 335 | `research/PHASE_7_3_PER_CASE_RESULTS.md` | 1843 | `ab247ba78f6d576777203c1e38c5bf1ee57336202ea85473d7801e4494f6346f` | Untracked (pre-existing, not in proposal) |
| 336 | `research/PHASE_7_INTEGRATION_VALIDATION.md` | 1002 | `68019d7bdac08794b06975905b4346041202cb37cadd154389ca8dd04a59dd86` | Untracked (pre-existing, not in proposal) |
| 337 | `research/PHASE_7_REPRODUCIBILITY_REPORT.md` | 2516 | `e77cf3d15d431dc11633a8263ab702f63ce04890bd87630ed5c41ff9981178d0` | Untracked (pre-existing, not in proposal) |
| 338 | `research/PHASE_7_SECURITY_VALIDATION.md` | 897 | `849a031f82d31b045e0ed7691500c40288ea504c17c7e1c69354255c76332098` | Untracked (pre-existing, not in proposal) |
| 339 | `research/PHASE_8_ARCHITECTURE_REPORT.md` | 229 | `91a0390edd9f85326925309d7a2814896d46863f3ce9ceca41c8c4244bb554ef` | Untracked (pre-existing, not in proposal) |
| 340 | `research/PHASE_8_IMPLEMENTATION_REPORT.md` | 636 | `eb9aa20934b5635a6ad6fc8d5ea419156709025e12698c2de1acb55877b4d8e8` | Untracked (pre-existing, not in proposal) |
| 341 | `research/PHASE_8_INTEGRATION_VALIDATION_REPORT.md` | 173 | `485f40a65b6d8ee21d148bf93fe43df077b4acf9dfc00fd679b6e7cd28b2ddd4` | Untracked (pre-existing, not in proposal) |
| 342 | `research/PHASE_8_REPRODUCIBILITY_REPORT.md` | 330 | `fb2754d08318837cdbed08f9c4a57a2fc29d2e7610c75e57c10c3c65a0e8545d` | Untracked (pre-existing, not in proposal) |
| 343 | `research/PHASE_8_SECURITY_VALIDATION_REPORT.md` | 260 | `c86d6bcd4420082cab8d1513cbceca61f35ce9f593cc67dc480b9531bbab2c74` | Untracked (pre-existing, not in proposal) |
| 344 | `research/PHASE_A_CURRENT_REPOSITORY_BASELINE.md` | 4632 | `410eb654193228615bcf0e3931a99eeeed487b79b09fa5730fb510ab667de08c` | Untracked (pre-existing, not in proposal) |
| 345 | `research/PHASE_B_CURATED_RELEASE_MANIFEST.md` | 6270 | `e1cf96604c0d6175e8abe7d86c2ef58e057c159d16c926cf23019ef8ade5335d` | Untracked (pre-existing, not in proposal) |
| 346 | `research/PHASE_C_CANONICAL_ARCHITECTURE_DECISION.md` | 2698 | `626345bde0c0983d43d4e11ac3f609a3ccf0f82929afa0874dcfbacfb0cf8fd4` | Untracked (pre-existing, not in proposal) |
| 347 | `research/PHASE_D_REPRODUCIBILITY_REPORT.md` | 2305 | `401a478f8973e19b77ef380e9f1562f1ddc8161f6c552858f871007c2334a6a8` | Untracked (pre-existing, not in proposal) |
| 348 | `research/PHASE_E_CODE_QUALITY_REPORT.md` | 1976 | `41cb0c949c6118a4048962a8c10793505cc9519d04eacf7afde15b0f4bb03c8b` | Untracked (pre-existing, not in proposal) |
| 349 | `research/PHASE_FINAL_FOUNDATION_READINESS_DECISION.md` | 1424 | `386f3ab10662aae8087ef995124060bc739dad4f7417081386fb09d703909672` | Untracked (pre-existing, not in proposal) |
| 350 | `research/PHASE_F_TEST_STRATEGY_AND_VALIDATION.md` | 2045 | `512cef1c5a459aae31c308ea8885d624b3dfc3c05bfc84f583b29cbf62fc2845` | Untracked (pre-existing, not in proposal) |
| 351 | `research/PHASE_G_SECURITY_REGRESSION_REPORT.md` | 2178 | `5e98750754254ce70bc8460caafd7b10b2fe606ed94c03f86ed7c20365b8981c` | Untracked (pre-existing, not in proposal) |
| 352 | `research/PHASE_H_DOCUMENTATION_CONSISTENCY_REPORT.md` | 1331 | `c58a80a80c9104240717ec2cfa9e82a87a5ef05b47968c848d2170a2ea738886` | Untracked (pre-existing, not in proposal) |
| 353 | `research/PHASE_I_FRESH_CHECKOUT_VALIDATION.md` | 1033 | `a4ef235f4a5abf86c2471141849afd1d4e1e52912480aa86ee88e0b1638aebc7` | Untracked (pre-existing, not in proposal) |
| 354 | `research/PHASE_J_INDEPENDENT_FINAL_AUDIT.md` | 1405 | `c8b7ec9453b76fcf2c04cbc29a836e84bb85d05c130d74845cf4ee51cf96aad4` | Untracked (pre-existing, not in proposal) |
| 355 | `research/POST_CRITICAL_INDEPENDENT_SECURITY_AUDIT.md` | 8183 | `b88a36a512abbc94f00f9d006fd517380660e81ab73069c7d294701f140b191f` | Untracked (pre-existing, not in proposal) |
| 356 | `research/POST_CRITICAL_REMEDIATION_TEST_REPORT.md` | 6812 | `e114a43f1066f517af37d1f0bb54ec62d7f78fe990e8b765736642a0b4293733` | Untracked (pre-existing, not in proposal) |
| 357 | `research/POST_REMEDIATION_FINDING_REGISTER.md` | 2946 | `07774865d45d9c09e972a0962cba0a37e43bd96fc07e11fd956312c4719234b2` | Untracked (pre-existing, not in proposal) |
| 358 | `research/POST_REMEDIATION_INDEPENDENT_AUDIT.md` | 4151 | `e8a792f63529ae87d42f886d330f552a87418ca68425da46e3d3c866c80440d5` | Untracked (pre-existing, not in proposal) |
| 359 | `research/POST_REMEDIATION_PROJECT_STATUS.md` | 2365 | `613bb23f94aa227616857f4ebf8ac4ad65d86bf7a4464d36323cb8ae11927c79` | Untracked (pre-existing, not in proposal) |
| 360 | `research/PROVENANCE_AUTHENTICITY_REVIEW.md` | 2858 | `c12bbe0588e98eeab680bc02782db2419e60fbf81bc3b7661ccf63738a5475e0` | Untracked (pre-existing, not in proposal) |
| 361 | `research/PUBLIC_RESEARCH_PROTOTYPE_RELEASE_READINESS.md` | 913 | `88f376e5461f76867b5211e830c6316ebec1af5283e879665ddbf483e54d8672` | Untracked (pre-existing, not in proposal) |
| 362 | `research/REPOSITORY_FILE_AND_GIT_INTEGRITY_REPORT.md` | 2101 | `a18363671bc75305f4ce3016f93bc4d57f486c1423119232672497217b1e6594` | Untracked (pre-existing, not in proposal) |
| 363 | `research/RESEARCH_FINDINGS.md` | 12096 | `bcc8c1fafe03db702d3cfbb2fa8d78574430e92aae3f6e7cc686313cda65d315` | Tracked (Class C) |
| 364 | `research/RFC1_ARCHITECTURE_INTEGRATION_AUDIT.md` | 2514 | `27320617559638be95179ad2de58ab2923ab81f0cc12093b5a2573866c74e4ea` | Untracked (pre-existing, not in proposal) |
| 365 | `research/RFC1_CANDIDATE_BUILD_REPORT.md` | 1363 | `e35caf73f04e5156d72fdafe7584ce57f031ca9823b6e91df3d9ace3473fe3ca` | Untracked (pre-existing, not in proposal) |
| 366 | `research/RFC1_CI_COMPATIBILITY_REPORT.md` | 1395 | `2f74c12ade6e0226a20686c45588b2e4e4aa492ee929b3c0dd98c9fce374bcfb` | Untracked (pre-existing, not in proposal) |
| 367 | `research/RFC1_CLI_VERIFICATION.md` | 2041 | `7587e57c55f44526748adbf95d8266ed42eecb417752ea415228917622bf13b4` | Untracked (pre-existing, not in proposal) |
| 368 | `research/RFC1_CURATED_MANIFEST.json` | 32447 | `b93f6eea5bf8de7e670e92a9b826f17be35b72b12f314005e4d3bb13f0978259` | Untracked (pre-existing, not in proposal) |
| 369 | `research/RFC1_CURATED_MANIFEST.md` | 2244 | `5c4e88ac5f9f6e18ba21e0e2700eaa7048adc99e4ccd2a6f7ae96a2fb780e4ac` | Untracked (pre-existing, not in proposal) |
| 370 | `research/RFC1_DEPENDENCY_CLOSURE_REPORT.md` | 4410 | `1f31bc0297c3aaaad35ef372109d559333470c8ba6a0e5c4a919b9a79673e693` | Untracked (pre-existing, not in proposal) |
| 371 | `research/RFC1_FINAL_INDEPENDENT_REVIEW.md` | 1833 | `cf7349a76b4b24b531a48488c98239c46753f1dd1120ac00b9c05addda8160ad` | Untracked (pre-existing, not in proposal) |
| 372 | `research/RFC1_FOUNDATION_CERTIFICATION_DECISION.md` | 1797 | `aa8ecef0fc55b4493d69126961383eb5a0514a60087ec12fa0954b5e7f893559` | Untracked (pre-existing, not in proposal) |
| 373 | `research/RFC1_REPOSITORY_BASELINE.md` | 3825 | `86687addb7da657ad81d946b15c90993c37ceb239133270ea8493a687df98f17` | Untracked (pre-existing, not in proposal) |
| 374 | `research/RFC1_REPRODUCIBILITY_VALIDATION.md` | 1379 | `46f1d78640d2f262c0866813ef1cda8152bf7aab69b0e85995afd95839ef09db` | Untracked (pre-existing, not in proposal) |
| 375 | `research/RFC1_SECURITY_REGRESSION_AUDIT.md` | 2342 | `86445923a64eb525bf55f431faf3ae49df15c39b2b0b12e5634ddf0b9886f340` | Untracked (pre-existing, not in proposal) |
| 376 | `research/RFC2_REMEDIATION_FINAL_DECISION.md` | 1196 | `a9fa3a003606766b687601a77da5a96348d1ae1215c76b9a6cf2ff1bce7f2615` | Untracked (pre-existing, not in proposal) |
| 377 | `research/RFC2_REMEDIATION_IMPLEMENTATION_REPORT.md` | 5002 | `b8e6abaa91470c8c6bcdb013a03659c760126d89ba1be65b4c02dce6271d5b67` | Untracked (pre-existing, not in proposal) |
| 378 | `research/RFC2_REMEDIATION_INDEPENDENT_REVIEW.md` | 1521 | `c91885a85bd2102f0af8c84b41633f4d36b9b84d07bf71e790447cefe0d85e3c` | Untracked (pre-existing, not in proposal) |
| 379 | `research/RFC2_REMEDIATION_SECURITY_AND_DATA_INTEGRITY_AUDIT.md` | 2168 | `643343cf413bfecd04157c304756eccdf45654cdc94dad8afb18f9cd791d572e` | Untracked (pre-existing, not in proposal) |
| 380 | `research/RFC2_REMEDIATION_TEST_VALIDATION_REPORT.md` | 1808 | `5f4a93ed477b5a6a6877cc716d08ba0aff77ec8f33a23b228f15f57a1720fdf1` | Untracked (pre-existing, not in proposal) |
| 381 | `research/SECURITY_ARCHITECTURE_FINAL_REGRESSION_REPORT.md` | 1521 | `ff41212cf7ce15f88b88e1e7c7375983d52dd5fec65177c9b70099ec5a2d4a39` | Untracked (pre-existing, not in proposal) |
| 382 | `research/SECURITY_DOCUMENTATION_CORRECTIONS.md` | 2440 | `ae74baaa73cc32b00d0488f6dcddbf17cddf5eae3485ac58f259d97d99f41085` | Untracked (pre-existing, not in proposal) |
| 383 | `research/SECURITY_REGRESSION_TEST_REPORT.md` | 1552 | `6c9e0e3f3da36c8b2402b422866b1096520efc027888209a6a8c558f92bfde34` | Untracked (pre-existing, not in proposal) |
| 384 | `research/SECURITY_REGRESSION_TEST_REPORT_ROUND2.md` | 1444 | `610bea9e0859cdbeaaf2630e44fa2b8da06e2facec554be6a3b9ce0b9479da82` | Untracked (pre-existing, not in proposal) |
| 385 | `research/SOFTWARE_DEBUGGING_DOMAIN_SECURITY_REPORT.md` | 6220 | `d7ad412233be7e66aef68c692debf64fd41aaf1e8029d9a996bc65056af2afcf` | Untracked (pre-existing, not in proposal) |
| 386 | `research/STATIC_ANALYSIS_HARDENING_REPORT.md` | 4910 | `e0297a26004cbb64d9c454bb4cb8b9e7362cac59d5c86790879fe4adf92ad53a` | Untracked (pre-existing, not in proposal) |
| 387 | `research/STATIC_PATH_AND_SYMLINK_SECURITY_REPORT.md` | 1452 | `443ac06993453b384485bca0eb0660ba4950e632b61b8253ec776fa754debdfc` | Untracked (pre-existing, not in proposal) |
| 388 | `research/SYNTHETIC_EVIDENCE_AUTHORIZATION_REMEDIATION.md` | 7487 | `75ea62e79e792eee0fc2117cc301cc69f7f35278000b61f495d8f1220106a933` | Untracked (pre-existing, not in proposal) |
| 389 | `research/TEST_EXECUTION_CLASSIFICATION_REPORT.md` | 3975 | `9b871ca5a8c21229c722d2f05661fa53084838d4c269d3c93b4495f00e905887` | Untracked (pre-existing, not in proposal) |
| 390 | `research/TRUST_ADVERSARIAL_VALIDATION_REPORT.md` | 6200 | `7005357d8a88664cc3afcbc7e39130163859f62208f27109c07b440bdf5b0204` | Untracked (pre-existing, not in proposal) |
| 391 | `research/TRUST_CRYPTOGRAPHIC_APPROVAL_REPORT.md` | 4794 | `6932b902750a9cac7ae50d4a7298b9dcc9182c0c01ccee4c3df84096138fbdfd` | Untracked (pre-existing, not in proposal) |
| 392 | `research/TRUST_ENFORCEMENT_INTEGRATION_REPORT.md` | 4273 | `3783ac39798fd76c1b15cba73f8131b5eb719c617f55f2a4c7af4cce24665a71` | Untracked (pre-existing, not in proposal) |
| 393 | `research/TRUST_FINAL_ARCHITECTURE_REPORT.md` | 5449 | `aae587a49aeabf715ba15a57e8413fc8d48b139042cd3691b26fc10f961a7f78` | Untracked (pre-existing, not in proposal) |
| 394 | `research/TRUST_INDEPENDENT_SECURITY_AUDIT.md` | 8483 | `8c61a96ca5c4e25d2be3948e88551d2ddeca59921338cc6bc314519f3d78cc99` | Untracked (pre-existing, not in proposal) |
| 395 | `research/TRUST_LEAKAGE_AUDIT.md` | 4483 | `fb5a3f70ad333980826f38dcc821286570896d9d864f19f9d4a490e6de50a3e5` | Untracked (pre-existing, not in proposal) |
| 396 | `research/TRUST_PROVENANCE_AND_EVIDENCE_REPORT.md` | 5017 | `bdd54d7de7b8d8fdd2e42f9682a4689d22ddbbb16ffcc53b53f4a9b7428a5757` | Untracked (pre-existing, not in proposal) |
| 397 | `research/TRUST_REMEDIATION_IMPLEMENTATION_REPORT.md` | 6180 | `8ab13a57a446f3332469af2c4db0a622597e6ed797c4f48bb42cb0305d7048f9` | Untracked (pre-existing, not in proposal) |
| 398 | `research/TRUST_STORE_AND_MANIFEST_INPUT_SECURITY_REPORT.md` | 1322 | `42f578b11c2355ab9a8a6717d083e50fe6a601d52adbdc753c897b6b300965d0` | Untracked (pre-existing, not in proposal) |
| 399 | `research/TRUST_TEST_COVERAGE_REPORT.md` | 4162 | `02b0df0adb89468a8b59bd901630207eaa9de8cc1cadeb0b6632db6ef591fc67` | Untracked (pre-existing, not in proposal) |
| 400 | `research/eval_phase44.py` | 2552 | `726bf89ca527c85d76f3ac924aab6d2b1867156ea4db685dc09ee1a507a14864` | Untracked (pre-existing, not in proposal) |
| 401 | `research/eval_phase61.py` | 6713 | `8b3996b85318dd65eaceca66651017f9248c222b85fcda2897abab98d0cf87c5` | Untracked (pre-existing, not in proposal) |
| 402 | `research/generate_holdout_benchmarks.py` | 8403 | `131dcd46946ac3bf5f4decba4018c833263e5bdc6802118331314926dd764f86` | Untracked (pre-existing, not in proposal) |
| 403 | `research/phase44_results.json` | 19282 | `1651392200517824cbe7475779d43658b389a439428f56dd55af1debf6930a68` | Untracked (pre-existing, not in proposal) |
| 404 | `research/prior_art/AUTONOMOUS_DISCOVERY_REVIEW.md` | 10761 | `7fb00f473722c460143963767c6d17606d2ec14373fa2800d832bfb46799ee9a` | Tracked (Class A) |
| 405 | `research/prior_art/CAUSAL_ENGINEERING_REVIEW.md` | 7917 | `dfd69743d334b00f5c0b34ac40b4d99c28cf3dd54e3ede118b7a561eb4e48d0c` | Tracked (Class A) |
| 406 | `research/prior_art/COMPETITIVE_LANDSCAPE.md` | 21648 | `30283f2bcb59cefee5ab6131d5c1288e45a7b034cbc4413afacd38a50473dcc5` | Untracked (Class D/E) |
| 407 | `research/prior_art/EXPERIMENT_SELECTION_REVIEW.md` | 10938 | `6046bc8f0ed71b6e9c84e2c47989d861985019687a7a399c590b52ce31f5203e` | Tracked (Class A) |
| 408 | `research/prior_art/GENERAL_ENGINEERING_REVIEW.md` | 7103 | `4160d95b0c98f89895261b59c9c505213832e923a9112011752b909efa87bbee` | Tracked (Class A) |
| 409 | `research/prior_art/REFERENCES.md` | 15383 | `7be040eaa0ca0384e11ed80f3139059980660c5febd80fb282e9dcb5dcf0d71f` | Tracked (Class A) |
| 410 | `research/prior_art/RESEARCH_GAPS.md` | 15836 | `5ebe2ab3c608c8d74e0cd69ae1e11f93095fd198168e0a0786b0c91126d8ecd4` | Untracked (Class D/E) |
