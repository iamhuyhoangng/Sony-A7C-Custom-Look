"""Adapter skeleton — dùng khi API candidate RC2 đổi tên/chữ ký so với RC1.

Quy ước (fail-closed):
- Mỗi case_<id> trả observation dict JSON-sạch (số hữu hạn, bool thật).
- Chưa chạy được (thiếu module/nền tảng/phụ thuộc) -> raise BlockedError
  từ rc2_regression_runner; case thành BLOCKED executed=false.
- Exception của candidate mà case đang regression (vd A0/A15 crash) phải
  ghi vào observation["exception"], không raise, để thành FAIL đúng nghĩa.
- Cấm stub thay deps, cấm reference_mock làm candidate, cấm ghi tay PASS:
  runner tự chấm bằng evaluator + validate re-evaluate observation.

CandidateAdapter trong rc2_regression_runner.py là bản đầy đủ theo API RC1;
file này chỉ là khung khi cần viết adapter mới.
"""
from rc2_regression_runner import BlockedError  # noqa: F401  (re-export cho adapter mới)


class AdapterSkeleton:
    def __init__(self, candidate_root):
        self.candidate_root = candidate_root

    # staging / packaging
    def case_a0(self, shared): raise BlockedError("chưa implement")
    def case_a0b(self, shared): raise BlockedError("chưa implement")
    def case_a10(self, shared): raise BlockedError("chưa implement")
    def case_a11(self, shared): raise BlockedError("chưa implement")
    def case_a12(self, shared): raise BlockedError("chưa implement")
    def case_a13(self, shared): raise BlockedError("chưa implement")
    def case_a14(self, shared): raise BlockedError("chưa implement")
    def case_a15(self, shared): raise BlockedError("chưa implement")
    def case_a16(self, shared): raise BlockedError("chưa implement")
    # lock
    def case_b7(self, shared): raise BlockedError("chưa implement")
    # session
    def case_c4(self, shared): raise BlockedError("chưa implement")
    def case_c7(self, shared): raise BlockedError("chưa implement")
    def case_c11(self, shared): raise BlockedError("chưa implement")
    def case_c19(self, shared): raise BlockedError("chưa implement")
    # input
    def case_d2(self, shared): raise BlockedError("chưa implement")
    def case_d7(self, shared): raise BlockedError("chưa implement")
    def case_d8(self, shared): raise BlockedError("chưa implement")
