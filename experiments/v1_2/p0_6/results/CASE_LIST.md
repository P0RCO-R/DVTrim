# P0-6 case list (57 reconstructed P1-A-review-derived + 12 P0-2)

Acceptance scopes: ACCEPT-CORE = known TID {1,28,49} only, RPU-derived reference; ACCEPT-RPUORDER = crafted RPU, bitstream-order test; ACCEPT-AUX = known TID with L8 extras / length variants (CM2.9 ignores extras); DOC-ONLY = dovi_tool already collapsed duplicate; EXCLUDE = unknown target/TID deviation (metadata research only).

## Class summary

| class | n | rc0 | py_ref 0 LSB |
|---|---:|---:|---:|
| id_accept | 16 | 16 | 16 |
| flatten_accept | 5 | 5 | 5 |
| rpu_order_accept | 3 | 3 | 3 |
| extras | 5 | 5 | 5 |
| dedup_note | 2 | 2 | 2 |
| unknown_target | 26 | 26 | 0 |

## Cases

| case | class | scope | ver | L2 order | L8 order | unknown | rc | out sha12 | py 0LSB |
|---|---|---|---|---|---|---|---|---|---|
| rv_l2_allfields | id_accept | ACCEPT-CORE | v205 | [2081] | [] | - | 0 | 5c977e6bdfe8 | yes |
| rv_l2_lift04_l5 | id_accept | ACCEPT-CORE | v205 | [2081] | [] | - | 0 | 80afc6eb988f | yes |
| rv_l2_lift04_nol5 | id_accept | ACCEPT-CORE | v205 | [2081] | [] | - | 0 | 80afc6eb988f | yes |
| rv_l2_ms_minus1 | id_accept | ACCEPT-CORE | v205 | [2081] | [] | - | 0 | 80afc6eb988f | yes |
| rv_l2_ms_neg0p5 | id_accept | ACCEPT-CORE | v205 | [2081] | [] | - | 0 | 80afc6eb988f | yes |
| rv_l2_only_t28 | id_accept | ACCEPT-CORE | v205 | [2851] | [] | - | 0 | 80afc6eb988f | yes |
| rv_l2_order_t49_t28_t1 | id_accept | ACCEPT-CORE | v205 | [2081,2851,3079] | [] | - | 0 | e7eee79a4787 | yes |
| rv_l2_t28_l8_t1 | id_accept | ACCEPT-CORE | v510 | [2851] | [1] | - | 0 | 80afc6eb988f | yes |
| rv_l8_allfields | id_accept | ACCEPT-CORE | v510 | [] | [1] | - | 0 | 5c977e6bdfe8 | yes |
| rv_l8_ms1p0 | id_accept | ACCEPT-CORE | v510 | [] | [1] | - | 0 | 80afc6eb988f | yes |
| rv_l8_ms_neg0p5 | id_accept | ACCEPT-CORE | v510 | [] | [1] | - | 0 | 80afc6eb988f | yes |
| rv_l8_only | id_accept | ACCEPT-CORE | v510 | [] | [1] | - | 0 | 80afc6eb988f | yes |
| rv_l8_order_t1_t28 | id_accept | ACCEPT-CORE | v510 | [] | [1,28] | - | 0 | 467e1fa0ced8 | yes |
| rv_l8_order_t28_t1 | id_accept | ACCEPT-CORE | v510 | [] | [1,28] | - | 0 | 467e1fa0ced8 | yes |
| rv_l8_order_t49_t28_t1 | id_accept | ACCEPT-CORE | v510 | [] | [1,28,49] | - | 0 | e7eee79a4787 | yes |
| rv_shot2_l8_t28 | id_accept | ACCEPT-CORE | v510 | [];[] | [28];[28] | - | 0 | 80afc6eb988f,80afc6eb988f | yes |
| rv_l2_dup_t28_shot_frame | flatten_accept | ACCEPT-CORE | v205 | [2851] | [] | - | 0 | 467e1fa0ced8 | yes |
| rv_l8_shot_t28_frame_t1 | flatten_accept | ACCEPT-CORE | v510 | [] | [1,28] | - | 0 | 467e1fa0ced8 | yes |
| rv_shot2_l2_t28_frame1_t1 | flatten_accept | ACCEPT-CORE | v205 | [2851];[2081,2851] | [];[] | - | 0 | 80afc6eb988f,467e1fa0ced8 | yes |
| rv_shot2_l8_t28_frame1_t1 | flatten_accept | ACCEPT-CORE | v510 | [];[] | [28];[1,28] | - | 0 | 80afc6eb988f,467e1fa0ced8 | yes |
| rv_shot2_l8_t28_frame1_t28 | flatten_accept | ACCEPT-CORE | v510 | [];[] | [28];[28] | - | 0 | 80afc6eb988f,467e1fa0ced8 | yes |
| rv_dup_l2_2081 | rpu_order_accept | ACCEPT-RPUORDER | v205 | [2081,2851,3079,2081] | [] | - | 0 | 984379c22d31 | yes |
| rv_dup_l8_t1 | rpu_order_accept | ACCEPT-RPUORDER | v510 | [] | [1,28,1] | - | 0 | bbe0c881b19c | yes |
| rv_unsorted_l8_t28_then_t1 | rpu_order_accept | ACCEPT-RPUORDER | v510 | [] | [28,1] | - | 0 | 80afc6eb988f | yes |
| rv_l8_extras | extras | ACCEPT-AUX | v510 | [] | [1] | - | 0 | 80afc6eb988f | yes |
| rv_l8_len12 | extras | ACCEPT-AUX | v510 | [] | [1] | - | 0 | 80afc6eb988f | yes |
| rv_l8_len13 | extras | ACCEPT-AUX | v510 | [] | [1] | - | 0 | 80afc6eb988f | yes |
| rv_l8_len19 | extras | ACCEPT-AUX | v510 | [] | [1] | - | 0 | 80afc6eb988f | yes |
| rv_l8_len25 | extras | ACCEPT-AUX | v510 | [] | [1] | - | 0 | 80afc6eb988f | yes |
| rv_l2_dup_t1 | dedup_note | DOC-ONLY | v205 | [2081] | [] | - | 0 | 467e1fa0ced8 | yes |
| rv_l8_dup_t28 | dedup_note | DOC-ONLY | v510 | [] | [28] | - | 0 | 467e1fa0ced8 | yes |
| rv_l2_nine | unknown_target | EXCLUDE | v205 | [1787,2081,2112,2851,3079] | [] | 1787,2112 | 0 | 80afc6eb988f | - |
| rv_l2_t16_only | unknown_target | EXCLUDE | v205 | [1787] | [] | 1787 | 0 | bb76cef3da17 | - |
| rv_l2_t16_t1 | unknown_target | EXCLUDE | v205 | [1787,2081] | [] | 1787 | 0 | 467e1fa0ced8 | - |
| rv_l2_t16_t28 | unknown_target | EXCLUDE | v205 | [1787,2851] | [] | 1787 | 0 | 6f7ec45e6701 | - |
| rv_l2_t16_t42 | unknown_target | EXCLUDE | v205 | [1787,2112] | [] | 1787,2112 | 0 | 08a58ee567eb | - |
| rv_l2_t16_zero | unknown_target | EXCLUDE | v205 | [1787] | [] | 1787 | 0 | bb67eb501828 | - |
| rv_l2_t1_t16 | unknown_target | EXCLUDE | v205 | [1787,2081] | [] | 1787 | 0 | 467e1fa0ced8 | - |
| rv_l2_t28_t42 | unknown_target | EXCLUDE | v205 | [2112,2851] | [] | 2112 | 0 | 80afc6eb988f | - |
| rv_l2_t37_only | unknown_target | EXCLUDE | v205 | [3388] | [] | 3388 | 0 | 80afc6eb988f | - |
| rv_l2_t37_t28 | unknown_target | EXCLUDE | v205 | [2851,3388] | [] | 3388 | 0 | 467e1fa0ced8 | - |
| rv_l2_t42_l8_t1 | unknown_target | EXCLUDE | v510 | [2112] | [1] | 2112 | 0 | 80afc6eb988f | - |
| rv_l2_t42_l8_t1_swapped | unknown_target | EXCLUDE | v510 | [2112] | [1] | 2112 | 0 | 80afc6eb988f | - |
| rv_l2_t42_only | unknown_target | EXCLUDE | v205 | [2112] | [] | 2112 | 0 | 80afc6eb988f | - |
| rv_l2_t42_t1 | unknown_target | EXCLUDE | v205 | [2081,2112] | [] | 2112 | 0 | 467e1fa0ced8 | - |
| rv_l2_t42_t16 | unknown_target | EXCLUDE | v205 | [1787,2112] | [] | 1787,2112 | 0 | 08a58ee567eb | - |
| rv_l2_t42_t28 | unknown_target | EXCLUDE | v205 | [2112,2851] | [] | 2112 | 0 | 80afc6eb988f | - |
| rv_l2_t42_t49 | unknown_target | EXCLUDE | v205 | [2112,3079] | [] | 2112 | 0 | 467e1fa0ced8 | - |
| rv_l2_t42_zero | unknown_target | EXCLUDE | v205 | [2112] | [] | 2112 | 0 | bb67eb501828 | - |
| rv_l2_t49_t42 | unknown_target | EXCLUDE | v205 | [2112,3079] | [] | 2112 | 0 | 467e1fa0ced8 | - |
| rv_l8_t16_only | unknown_target | EXCLUDE | v510 | [] | [16] | 16 | 0 | 80afc6eb988f | - |
| rv_l8_t16_t1 | unknown_target | EXCLUDE | v510 | [] | [1,16] | 16 | 0 | 467e1fa0ced8 | - |
| rv_l8_t1_then_t42 | unknown_target | EXCLUDE | v510 | [] | [1,42] | 42 | 0 | 467e1fa0ced8 | - |
| rv_l8_t27_only | unknown_target | EXCLUDE | v510 | [] | [27] | 27 | 0 | 80afc6eb988f | - |
| rv_l8_t37_only | unknown_target | EXCLUDE | v510 | [] | [37] | 37 | 0 | 80afc6eb988f | - |
| rv_l8_t42_then_t1 | unknown_target | EXCLUDE | v510 | [] | [1,42] | 42 | 0 | 467e1fa0ced8 | - |
| rv_l8_t48_only | unknown_target | EXCLUDE | v510 | [] | [48] | 48 | 0 | 80afc6eb988f | - |
