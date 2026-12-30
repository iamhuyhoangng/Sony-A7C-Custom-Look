# HOANG MUSE COLOR QA TOOLKIT — Phase 22E (synthetic QA harness)

Bộ công cụ kiểm chứng độc lập cho scorer màu Phase 22E: CIEDE2000 tham
chiếu, scorer trọng số khóa 35/20/15/10/10/5/5, kiểm thử synthetic,
phân tích độ nhạy trọng số, bootstrap/permutation theo cặp, audit
contamination và ROI placeholder. Chỉ dùng Python standard library,
không cần cài thêm phần mềm, không GUI.

## Trạng thái và giới hạn phạm vi (đọc trước khi dùng)

- Đây là **harness QA synthetic**, không phải kết quả nghiệm thu.
  Checkpoint `READY_FOR_INDEPENDENT_QA` chưa được bàn giao tại thời
  điểm đóng gói (2026-12-23); toolkit này không nghiệm thu bất kỳ
  patch nào.
- Recipe vẫn là **CANDIDATE LEVEL B**; **REAL CAMERA: NO-GO**;
  `isp_sync_gate=0`. Không có gì trong gói này thay đổi các trạng
  thái đó.
- **Synthetic PASS không nâng thành PASS thật.** Việc 15/15 test
  synthetic đạt, ΔE00 khớp oracle Sharma34 và 14/14 mutant bị diệt
  chỉ chứng minh harness tự nhất quán trên dữ liệu tổng hợp/oracle
  công khai. Nó không chứng minh chất lượng màu trên ảnh thật, không
  chứng minh recipe đúng trên máy ảnh thật, và không thay thế dữ
  liệu đo thật, ROI đo thật hay tiêu chí nghiệm thu định trước.

## Nội dung gói và mapping nguồn

Nguồn: `~/workspace/PHASE22E_MUSE_RESEARCH/qa_workspace/` (VM).
Không file nào bị đổi tên; mapping là đồng nhất (identity), trừ
`README.md` được viết lại/mở rộng từ README nguồn để chuẩn hóa
verdict và hướng dẫn chạy, và hai file đóng gói mới được thêm vào.

| File trong gói | Nguồn | Ghi chú |
|---|---|---|
| `reference_deltae.py` | `qa_workspace/reference_deltae.py` | Copy nguyên văn. CIEDE2000 độc lập (kL=kC=kH=1), oracle Sharma34, 14 mutant cố ý |
| `scorer_qa.py` | `qa_workspace/scorer_qa.py` | Copy nguyên văn. Trọng số 35/20/15/10/10/5/5, chính sách thiếu thành phần, khoảng điểm, sensitivity OAT/Dirichlet/critical-shift, paired bootstrap, sign-flip permutation, audit contamination + ROI placeholder |
| `test_synthetic_qa.py` | `qa_workspace/test_synthetic_qa.py` | Copy nguyên văn, bảo toàn toàn bộ 15 test synthetic đã có |
| `run_synthetic_demo.py` | `qa_workspace/run_synthetic_demo.py` | Copy nguyên văn. Demo xác định (seed cố định) |
| `synthetic_demo_output.json` | `qa_workspace/synthetic_demo_output.json` | Copy nguyên văn. Output demo đã ghi lại; tái tạo được bằng `run_synthetic_demo.py` (trường `env` có thể khác theo máy) |
| `README.md` | Viết lại từ `qa_workspace/README.md` | File này: chuẩn verdict + hướng dẫn Windows/VM |
| `DEPENDENCIES_AND_LICENSE.md` | Mới khi đóng gói | Dependency và giấy phép/ghi nguồn |
| `MANIFEST.sha256` | Mới khi đóng gói | SHA-256 của 7 file còn lại trong gói (manifest không tự hash chính nó; hash của file zip được báo cáo bên ngoài gói) |

## Chuẩn hóa verdict (bắt buộc)

Verdict chính thức chỉ thuộc một trong các loại sau. Thứ tự xét:
tính hợp lệ của dữ liệu trước, tính đầy đủ sau, đạt/không đạt tiêu
chí cuối cùng. Không verdict nào được "nâng cấp" bằng cách bỏ qua
một tầng kiểm tra.

| Verdict | Điều kiện |
|---|---|
| `INVALID` | Có ROI giả (placeholder), ROI sai nguồn (không phải đo thật trên đúng ảnh), ROI sai scene, hoặc dữ liệu đầu vào không đúng đối tượng được tuyên bố đo. Kết quả liên quan bị loại bỏ hoàn toàn: không tính điểm, không so sánh, không dùng làm bằng chứng theo bất kỳ hướng nào. Audit gắn cờ (ví dụ bbox giống hệt nhau giữa các scene, `source != "measured"`) thì phải dừng verdict để kiểm chứng nguồn; nếu xác nhận giả/sai nguồn/sai scene → `INVALID`; nếu không chứng minh được tính hợp lệ → tối đa `INCONCLUSIVE`, tuyệt đối không `PASS`. |
| `INCONCLUSIVE` | Thiếu ROI bắt buộc, thiếu thành phần bắt buộc của scorer, hoặc thiếu dữ liệu cần thiết để xét tiêu chí đã định trước, trong khi dữ liệu hiện có không bị xác nhận là giả/sai. Không có điểm chính thức; không kết luận đạt hay không đạt. |
| `RELATIVE_TO_BASELINE_ONLY` | Thiếu Target tuyệt đối, nhưng đối chứng tương đối với baseline là hợp lệ (cùng scene, cùng ROI đo thật, cùng quy trình đo, baseline xác định rõ). Chỉ được tuyên bố hơn/kém baseline trong phạm vi đối chứng đó; không suy ra đạt chuẩn tuyệt đối, không gọi là PASS. |
| `PASS` (tuyệt đối) | Chỉ khi **đủ dữ liệu hợp lệ** (mọi ROI bắt buộc đều đo thật, đúng scene, đúng nguồn; coverage = 1.0; có Target; không contamination tuning/hold-out) **và** vượt/đạt mọi tiêu chí đã định trước (pre-registered thresholds, gồm cả điều kiện bất định nếu tiêu chí có quy định). Thiếu bất kỳ điều kiện nào thì không phải PASS tuyệt đối. |
| `FAIL` | Đủ dữ liệu hợp lệ và đủ điều kiện xét như PASS, nhưng không đạt một hoặc nhiều tiêu chí định trước. FAIL chỉ tuyên bố khi dữ liệu hợp lệ và đầy đủ; dữ liệu giả/sai là `INVALID`, dữ liệu thiếu là `INCONCLUSIVE`, không trộn lẫn. |

### Quy tắc điểm số đi kèm

- **Không renormalize trọng số thiếu để tạo điểm chính thức.**
  Khi thiếu thành phần/ROI bắt buộc, đường chính thức là fail-closed
  (`policy="fail_closed"` ném `MissingComponent`) và verdict
  `INCONCLUSIVE` (hoặc `RELATIVE_TO_BASELINE_ONLY` nếu đủ điều kiện
  đối chứng tương đối như trên). Các policy `renormalize`,
  `zero_fill`, `worst_case` trong `scorer_qa.py` chỉ tồn tại để
  minh họa/phân tích độ nhạy và cho thấy renormalize thổi phồng
  điểm ra sao; số chúng trả về không bao giờ là điểm chính thức.
- **Khoảng điểm chỉ mô tả bất định.** `score_interval()` trả về
  khoảng [lo, hi] khi thành phần thiếu dao động trên toàn thang đo.
  Khoảng này không phải điểm, điểm giữa khoảng không phải điểm,
  và không được dùng để xếp hạng khi khoảng của hai phía chồng lấn
  nhau. Nó chỉ cho thấy mức bất định do thiếu dữ liệu gây ra.
- **Badge trong code không phải verdict.** `ABSOLUTE_CANDIDATE` chỉ
  nghĩa là đủ coverage để *xét* PASS tuyệt đối, không tự nó là
  PASS. Badge `RELATIVE` là trần (ceiling) khi có thiếu/placeholder,
  không tự động thành `RELATIVE_TO_BASELINE_ONLY` — verdict đó còn
  đòi hỏi đối chứng baseline hợp lệ như bảng trên. Người chạy QA
  phải áp bảng verdict này lên trên output của code.
- Mọi con số rời khỏi toolkit phải kèm `{seed, n, coverage, badge}`
  và verdict theo chuẩn trên; số không có các trường này không dùng
  làm bằng chứng.

## Kiểm chứng đã có (synthetic)

- `test_synthetic_qa.py`: 15 test unittest (property, mutation,
  false-PASS), seed cố định.
- ΔE00 so oracle Sharma34 (Sharma/Wu/Dalal 2005, 34 cặp): sai số
  tuyệt đối lớn nhất ≈ 4.9e-5, trong dung sai làm tròn 4 chữ số
  thập phân của giá trị kỳ vọng (5e-5).
- 14/14 mutant cố ý của CIEDE2000 bị diệt ở dung sai 5e-5 (ít nhất
  một cặp Sharma lệch quá dung sai).
- Các con số này kiểm chứng harness, không kiểm chứng recipe, patch
  hay máy ảnh thật (xem mục giới hạn phạm vi).

## Yêu cầu chạy

- Python ≥ 3.10. Chỉ standard library (`math`, `hashlib`,
  `itertools`, `random`, `json`, `platform`, `sys`, `unittest`).
- Không pip install, không mạng, không GUI, không quyền admin.
- Chi tiết dependency/giấy phép: `DEPENDENCIES_AND_LICENSE.md`.

## Hướng dẫn chạy trên VM / Linux

```bash
mkdir -p /tmp/qa_toolkit && cd /tmp/qa_toolkit
unzip /duong/dan/HOANG_MUSE_COLOR_QA_TOOLKIT.zip
sha256sum -c MANIFEST.sha256        # mọi dòng phải OK
python3 --version                   # >= 3.10
python3 -m unittest -v              # kỳ vọng: Ran 15 tests ... OK
python3 reference_deltae.py         # REFERENCE max_err ~4.9e-5; 14 mutant killed=True
python3 run_synthetic_demo.py       # in JSON demo (seed cố định)
```

## Hướng dẫn chạy trên Windows (PowerShell)

Giải nén bằng Explorer (chuột phải → Extract All) hoặc PowerShell.
Không cần đổi execution policy vì chỉ gọi trực tiếp `py`/`python`.

```powershell
Expand-Archive -Path .\HOANG_MUSE_COLOR_QA_TOOLKIT.zip -DestinationPath .\HOANG_MUSE_COLOR_QA_TOOLKIT
cd .\HOANG_MUSE_COLOR_QA_TOOLKIT
py -3 --version                     # >= 3.10; nếu không có py launcher thì dùng: python --version
py -3 -m unittest -v                # kỳ vọng: Ran 15 tests ... OK
py -3 reference_deltae.py           # REFERENCE max_err ~4.9e-5; 14 mutant killed=True
py -3 run_synthetic_demo.py         # in JSON demo (seed cố định)
```

Kiểm tra hash trên Windows: so sánh output của lệnh sau với dòng
tương ứng trong `MANIFEST.sha256` (lặp cho từng file cần kiểm):

```powershell
Get-FileHash .\reference_deltae.py -Algorithm SHA256
Get-Content .\MANIFEST.sha256
```

Lưu ý Windows: nếu `py`/`python` mở Microsoft Store thay vì chạy
Python, máy chưa có Python thật trong PATH — cài Python ≥ 3.10 từ
python.org (tick "Add python.exe to PATH") rồi mở lại PowerShell.
Toolkit không tự cài gì và không cần gói ngoài.

## Tái tạo output demo

`synthetic_demo_output.json` là output đã ghi trên VM
(Python 3.12.3, Linux). Chạy lại `run_synthetic_demo.py` cho cùng
các số synthetic (seed cố định); chỉ trường `env` (phiên bản
Python/nền tảng) thay đổi theo máy. Nếu các số synthetic khác đi,
hãy coi đó là dấu hiệu code đã bị sửa và kiểm tra lại
`MANIFEST.sha256` trước khi tin bất kỳ kết quả nào.
