# Fixture synthetic — chỉ cho self-test, không phải candidate

Thư mục này chứa adapter giả lập observation để kiểm tra chính runner
(`--self-test`): một bản "tốt" và một bản mô phỏng actual RC1 đã ghi trong
`qa_part2_results.json`. Không import code Anti, không chạy lại RC1,
không phải `reference_mock` dùng làm candidate — candidate mode của runner
từ chối mọi path chứa `synthetic`/`fixture`/`mock`.

Verdict self-test luôn gắn nhãn `SELFTEST_*_NOT_CANDIDATE`.
Locks: NO-GO, `isp_sync_gate=0`, body 0/18, freeze ACTIVE.
