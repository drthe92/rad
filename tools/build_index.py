#!/usr/bin/env python3
"""Dựng lại index.html (hub tra cứu) từ frontmatter của 132 lesson.md.
Giữ microcopy đã biên tập (tiêu đề/mô tả/ảnh trong thẻ cũ), bổ sung thẻ mới
cho bài tổng quan, tabs phân hệ, chips RADS, dark mode, table view.

Chạy: python3 tools/build_index.py   (từ thư mục gốc repo)
Idempotent: chạy lại vẫn cho kết quả như nhau.
"""
import html
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import cdn
except Exception:
    cdn = None

# Ảnh thumbnail đã biên tập cho từng bài: `{unit_id: tên_file_trong_<slug>/images/}`.
# Chép 1 lần từ các thẻ hub cũ (bản 2,58 MB trước commit 47f6e4d5) — hub KHÔNG nạp
# lại ảnh từ lesson.md nên bảng này là nguồn duy nhất giữ đúng "ảnh cũ" của bài.
# Bài chưa có trong bảng (worker vừa thêm) → fallback ảnh đầu tiên của lesson.md.
HUB_THUMBS_FILE = Path(__file__).resolve().parent / "hub_thumbs.json"


def load_thumbs():
    try:
        data = json.loads(HUB_THUMBS_FILE.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in data.items()}
    except Exception:
        return {}


HUB_THUMBS = load_thumbs()

# Biến thể thumbnail 400 px (`tools/make_hub_thumbs.py` sinh + `upload_hub_thumbs.py`
# đẩy lên R2 prefix `thumbs/`). Chỉ dùng biến thể khi item đã `live` (object đã nằm
# trên R2) — tránh hub trỏ vào URL 404 khi chưa upload.
HUB_VARIANTS_FILE = Path(__file__).resolve().parent / "hub_thumbs_variants.json"


def load_variants():
    try:
        data = json.loads(HUB_VARIANTS_FILE.read_text(encoding="utf-8"))
        return {str(k): v for k, v in (data.get("items") or {}).items()
                if isinstance(v, dict) and v.get("live")}
    except Exception:
        return {}


HUB_VARIANTS = load_variants()

# Mô tả đã chuẩn hoá cho 26 bài `primary_pattern` (rad-desc-fix-002) nằm trong
# build_lesson_pages.PATTERN_DESC — dùng lại nguyên câu để hub KHỚP meta trang bài,
# không chép tay 26 chuỗi sang đây (tránh lệch về sau).
try:
    import build_lesson_pages as _blp
    PATTERN_DESC = getattr(_blp, "PATTERN_DESC", {}) or {}
except Exception:
    _blp = None
    PATTERN_DESC = {}

CERT_LABEL = {"tong-hop-y-van": "Tổng hợp y văn",
              "ca-nguyen-van": "Ca nguyên văn",
              "suy-luan": "Suy luận"}
OV_DESC = "📚 Bài tổng quan hệ: bảng DDx bắt buộc + bài liên quan chéo."

# ── Mô tả thẻ hub: câu đầy đủ từ describe() (cùng nguồn với meta trang bài) ──
# Hub trước đây hiện "mẩu biên tập" cũ đọc từ index.html (nhiều câu vô nghĩa, vd 010
# chỉ là tiêu đề mục 5). Nay mỗi thẻ lấy đúng câu mô tả mà `build_lesson_pages.describe()`
# dùng cho meta description, làm sạch markdown rồi CẮT NGẮN để hub gọn:
#   • nguồn: describe() trên thân bài TRƯỚC mục tự lượng giá (## 6 / Tự lượng giá /
#     Bài liên quan) — câu quiz ("Ca 1 — … trước khi mở đáp án") không phải mô tả;
#   • cắt tối đa DESC_LIMIT ký tự, TẠI RANH GIỚI TỪ (không cắt giữa từ);
#   • ưu tiên dừng ở cuối câu (giữ dấu "." "!" "?" cuối) nếu câu đó ≥ 55 % giới hạn,
#     còn lại cắt ở khoảng trắng cuối và thêm "…" (bỏ dấu lửng ",;:–-" trước đó).
DESC_LIMIT = 120
QUIZ_DESC = re.compile(r"^(?:Ca|Câu|Case|CASE)\s*\d|^Câu hỏi|trước khi mở đáp án|"
                       r"Bấm để hiện|Ảnh trơn", re.I)
# dòng chú thích nguồn/caption ảnh lọt vào describe() — không dùng làm mô tả thẻ
BAD_DESC = re.compile(r"^Nguồn|Wikimedia Commons|CC BY|CC0|^\(?PMC\d|^Fig\.|"
                      r"Wikimedia-|CCBYSA", re.I)
LEARN_END = re.compile(r"^##\s*6\b.*$|^##\s*Tự lượng giá.*$|^##\s*Bài liên quan.*$", re.M)


def _desc_clean(t):
    """Bỏ markdown (đậm/nghiêng/link/ảnh/HTML) mà KHÔNG chèn khoảng trắng thừa."""
    t = t or ""
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"__(.+?)__", r"\1", t)
    t = re.sub(r"\*(.+?)\*", r"\1", t)
    t = re.sub(r"`(.+?)`", r"\1", t)
    t = re.sub(r"\*\*|\*|`", "", t)
    t = re.sub(r"&[a-z]+;", " ", t)
    t = re.sub(r"[\[\]]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s+([,;:.!?…])", r"\1", t)
    t = re.sub(r"([(\[])\s+", r"\1", t)
    return t


def cut_desc(text, limit=DESC_LIMIT):
    """Câu mô tả hub ≤ limit ký tự, cắt ở ranh giới từ, ưu tiên giữ dấu cuối câu."""
    t = _desc_clean(text)
    if len(t) <= limit:
        return t
    best = -1
    for mark in (". ", "! ", "? "):
        i = t.rfind(mark, 0, limit)
        if i > best:
            best = i
    if best >= int(limit * 0.55):
        return t[:best + 1].strip()
    head = t[:limit + 1]          # +1 để không cắt đúng giữa từ ở ký tự giới hạn
    sp = head.rfind(" ")
    if sp >= 40:
        head = head[:sp]
    head = head.rstrip()
    if head[-1:] in ".!?":        # tình cờ dừng đúng cuối câu → giữ nguyên
        return head
    return head.rstrip(" ,;:–—-") + "…"


def hub_desc(body):
    """Mô tả thẻ hub cho một lesson.md (plain text, chưa escape HTML)."""
    if _blp is None:
        return ""
    body = body or ""
    m = LEARN_END.search(body)
    learn = body[:m.start()] if m else body   # mục 1–5, bỏ khung tự lượng giá
    bad = lambda t: bool(QUIZ_DESC.search(t) or BAD_DESC.search(t))
    para, _ = _blp.describe(learn)
    text = _blp._tidy_desc(para) if para else ""
    if not text or bad(text):                 # câu quiz / caption nguồn → ứng viên kế
        for c in _blp.desc_candidates(learn):
            c2 = _blp._tidy_desc(c)
            if c2 and not bad(c2) and len(_blp._plain_cmp(c2)) >= 55:
                text = c2
                break
    if not text:
        return ""
    # describe() chỉ còn câu mô tả CHUNG (SITE_DESC) → để caller dùng mô tả biên tập cũ
    if text == _blp.SITE_DESC:
        return ""
    return cut_desc(text)


# Thứ tự chip RADS (LI-RADS, Lung-RADS, …) nay do JS trong tools/hub_template.html
# dựng từ data-t — một nguồn duy nhất, không nhân đôi danh sách ở đây.
# Tag lọc lưu trong data-t bằng prefix 1 ký tự (tiết kiệm ~1/4 dung lượng data-t).
PFX = {"pattern": "p", "anatomy": "a", "protocol": "t", "score": "s"}
# Nhãn tab gọn: icon + tên chuyên mục; số bài do JS đếm từ thẻ (refreshTabs).
TABS = [("", "🌐 Tất cả"), ("nguc", "🫁 Ngực"), ("bung", "🩺 Bụng"),
        ("thankinh", "🧠 Thần kinh"), ("msk", "🦴 MSK"), ("mat", "👁️ Mắt"),
        ("vu", "🌸 Vú"), ("spk", "🤰 Sản – Phụ khoa"), ("nhi", "👶 Nhi"), ("dauco", "👃 Đầu Cổ"),
        ("tim", "❤️ Tim"), ("canthiep", "🧰 Can thiệp")]


def spec_of(uid):
    try:
        n = int(str(uid))
    except ValueError:
        return "khac"
    return {0: "nguc", 1: "bung", 2: "thankinh", 3: "msk", 4: "mat",
            5: "vuspk", 6: "nhi", 7: "dauco", 8: "tim", 9: "canthiep"}.get(n // 100, "khac")


# ID 4 chữ số là dải tràn (overflow) — gán phân hệ thủ công cho đúng tab.
SPEC_OVERRIDE = {"6104": "nhi", "6105": "nhi", "6107": "nhi", "6108": "nhi", "6110": "nhi", "6134": "nhi", "6111": "nhi", "6112": "nhi", "6113": "nhi", "6114": "nhi", "6115": "nhi", "6116": "nhi", "6117": "nhi", "6120": "nhi", "6118": "nhi", "6121": "nhi", "1601": "vuspk", "1602": "vuspk", "1604": "vuspk", "1605": "vuspk", "1606": "vuspk", "1607": "vuspk", "1608": "bung", "1609": "vuspk", "1628": "vuspk", "1632": "vuspk", "1630": "vuspk", "1610": "vuspk", "1611": "vuspk", "1636": "vuspk", "1780": "nhi", "1801": "bung", "1803": "nhi", "1805": "nhi", "6102": "nhi", "6103": "nhi", "6701": "nhi", "1622": "dauco", "1633": "bung", "1634": "vuspk", "1635": "vuspk", "1637": "vuspk", "3003": "thankinh", "1627": "mat", "1613": "vuspk", "1614": "vuspk", "1600": "vuspk", "1690": "vuspk", "1691": "vuspk", "1692": "vuspk", "1693": "tim", "1408": "mat", "3004": "nhi", "1618": "vuspk", "1901": "bung", "1902": "bung", "1903": "bung", "1904": "bung", "1905": "bung", "1906": "bung", "1907": "bung", "1623": "vuspk", "1615": "msk", "1626": "vuspk", "1664": "vuspk", "1665": "vuspk", "1616": "vuspk", "1782": "nhi", "1420": "mat", "1421": "mat", "1410": "mat", "1795": "nhi", "1620": "vuspk", "1621": "vuspk", "1624": "vuspk", "1625": "nhi", "1640": "vuspk", "1804": "nhi", "1806": "bung", "1807": "bung", "1809": "bung", "1810": "bung", "3001": "nhi", "3002": "thankinh", "3012": "thankinh", "3013": "thankinh", "3014": "thankinh", "3015": "thankinh", "3016": "thankinh", "3017": "msk", "3018": "thankinh", "3019": "msk", "3020": "thankinh", "3021": "thankinh", "3022": "thankinh", "3024": "thankinh", "3025": "thankinh", "3026": "thankinh", "3027": "thankinh", "3030": "thankinh", "3031": "thankinh", "3032": "thankinh", "3033": "thankinh", "3034": "thankinh", "3035": "thankinh", "3036": "thankinh", "3037": "thankinh", "3038": "thankinh", "3039": "thankinh", "3040": "thankinh", "3041": "thankinh", "3043": "thankinh", "3023": "thankinh", "3046": "thankinh", "3005": "nhi", "3006": "nhi", "3009": "nhi", "3010": "nhi", "3047": "nhi", "3048": "nhi", "1703": "nhi", "1802": "nhi", "6101": "nhi", "6119": "nhi", "3050": "thankinh", "3008": "nhi", "1657": "vuspk", "1661": "vuspk", "1717": "vuspk", "1815": "nhi", "1816": "canthiep", "3011": "bung", "3051": "dauco", "3049": "nhi", "3052": "nhi", "3058": "nhi", "3063": "nhi", "3068": "nhi", "3069": "nhi", "3070": "nhi", "3071": "nhi", "1672": "vuspk", "1673": "vuspk", "3080": "nhi", "3085": "bung", "3087": "bung", "3081": "nhi"}


# ── Phân loại bài ID 4 chữ số (dải tràn) ──────────────────────────────────
# Đã rà tay 141 bài từng nằm ở "Khác" (2026-11). Bài mới ID 4 chữ số:
# hoặc thêm vào CLASSIFY_4D, hoặc gắn tag `vung:` khớp VUNG_SPEC; nếu không
# build_index.py sẽ DỪNG và liệt kê bài chưa phân loại (không được để "Khác").
CLASSIFY_4D = {
    "3743": "mat",    # viêm nội nhãn nấm nội sinh ở trẻ giảm bạch cầu hạt/sinh non (mắt – dịch kính/nhiễm nhi)
    "3665": "mat",    # xạ trị lại u tuyến yên/u vùng yên tái phát sau xạ trước (mắt – thần kinh nhãn khoa/xạ trị)
    "3645": "mat",    # viêm màng bồ đào trước liên quan JIA – tầm soát theo nguy cơ, dải mờ giác mạc, dính đồng tử (mắt – nhi khoa/khớp)
    "1857": "nguc",   # tràn dưỡng trấp màng phổi sau mổ cột sống ngực–thắt lưng
    "1896": "dauco",  # rò dưỡng trấp cổ sau nạo hạch cổ
    "1881": "nguc",   # tràn dưỡng trấp màng phổi sau chấn thương ngực kín
    "3137": "bung",   # bệnh gan do tuần hoàn Fontan (FALD)
    "1965": "nhi",     # huyết khối xoang tĩnh mạch não ở trẻ sơ sinh
    "1943": "nhi",     # viêm màng não mủ ở sơ sinh (GBS/E. coli) — não thất, áp-xe, tụ mủ
    "3115": "vuspk",   # FNAIT – xuất huyết nội sọ thai nhi (sản khoa – thai)
    "1466": "nhi",     # phù bạch huyết bẩm sinh ở trẻ (Milroy–Meige)
    "1467": "mat",     # màng trước võng mạc (ERM) – 4 giai đoạn Govetto
    "1492": "mat",     # PCO sau phacovitrectomy – YAG, năng lượng và nguy cơ bong võng mạc
    "1498": "mat",     # B-scan trước phẫu thuật đục thể thủy tinh – chỉ định xem hậu đoạn
    "1516": "mat",     # bệnh lý co kéo cận thị (MTM) – tách lớp hoàng điểm
    "1518": "mat",     # tách lớp võng mạc ngoại vi so với bong võng mạc
    "1469": "mat",     # bong võng mạc có lỗ sau tiêm nội nhãn (IVARD)
    "3138": "dauco",   # hoại tử xương hàm dưới sau xạ trị (hàm mặt – đầu cổ)
    "3143": "vuspk",   # mất xương do ức chế buồng trứng + AI ở phụ nữ tiền mãn kinh (DXA/AIBL)
    "3856": "tim",     # rò nhĩ trái – thực quản sau đốt rung nhĩ (tim – can thiệp điện sinh lý)
    "3445": "mat",     # hội chứng Terson – xuất huyết nội nhãn sau xuất huyết dưới nhện (mắt – thần kinh nhãn khoa/võng mạc)
    "3443": "mat",     # gãy sàn hốc mắt kiểu trapdoor / white-eyed blowout ở trẻ em (mắt – hốc mắt/chấn thương nhi)
    "3444": "mat",     # xuất huyết võng mạc trong chấn thương đầu do bạo hành ở trẻ nhũ nhi (AHT)
    "3305": "mat",     # TINU – viêm ống thận mô kẽ + viêm màng bồ đào (mắt – thận; ưu tiên tab Mắt theo AGENTS)
    "3307": "mat",     # CMV-AU – thể PSS-like/Fuchs-like, endothelitis (mắt – tiền phòng)
    "3314": "mat",     # Đo nhãn áp trên mắt ghép giác mạc (GAT/DCT/Tono-Pen/iCare; IFS)

    "1972": "dauco",  # hẹp lỗ hình lê bẩm sinh (CNPAS) — mũi xoang nhi, đầu cổ
    "1958": "vuspk",  # TACO – TRALI – AFE: phù phổi sau truyền máu ở sản phụ (sản khoa – hồi sức)
    "1472": "mat",    # viêm giác mạc do Acanthamoeba (giác mạc – nhiễm ký sinh)
    "1986": "nhi",    # viêm mô hoại tử ở trẻ (cấp cứu nhiễm trùng mô mềm nhi)
    "1968": "vuspk",  # seroma vùng cho vạt DIEP/TRAM (vú – tái tạo; tách về tab vú nhờ tag vung:vu)
    "1967": "bung",   # ACNES – đau thành bụng do chèn nhánh trước T10–T12
    "3152": "bung",   # Fournier – viêm cân mạc hoại tử tầng sinh môn (tiết niệu – sinh dục)
    "1891": "nhi",    # chấn thương thận kín ở trẻ (chấn thương – niệu nhi)
    "1984": "bung",   # màng ngăn ruột non do NSAID & CMUSE (tiêu hóa, người lớn)
    "3096": "bung",   # BK polyomavirus nephropathy (ghép thận)
    "6194": "mat",    # IIH ở trẻ — thần kinh–nhãn khoa, xếp tab Mắt theo AGENTS
    "6210": "mat",    # bong võng mạc sau mổ đục thể thủy tinh bẩm sinh ở trẻ — mắt (nhi–võng mạc)
    "6211": "mat",    # đục trục quang (VAO) sau mổ đục thể thủy tinh bẩm sinh — mắt (thể thủy tinh nhi)
    "6213": "mat",    # đục thể thủy tinh do chấn thương ở trẻ — mắt (chấn thương nhi)
    "6214": "mat",    # đục thể thủy tinh do xạ trị u nguyên bào võng mạc ở trẻ — mắt (ung thư mắt nhi)
    "3216": "mat",    # viêm giác mạc do nấm sợi (Fusarium/Aspergillus) — mắt (giác mạc)
    "3239": "mat",    # nang kết mạc khổng lồ trong hốc mắt sau múc nhãn cầu
    "3247": "mat",    # đục bao trước sau ICL phakic — mắt (đoạn trước – thể thủy tinh)
    "3248": "mat",    # hội chứng xoang câm (silent sinus syndrome) — mắt (hốc mắt – xoang)
    "3252": "mat",    # hội chứng bao chết (dead bag syndrome) — mắt (thể thủy tinh – bao)
    "3294": "mat",    # trẻ aphakia — UBM/AS-OCT đánh giá hỗ trợ bao trước IOL thứ phát
    "3299": "mat",    # haptic IOL trong khoang trên hắc mạc sau cố định xuyên củng mạc
    "3232": "mat",    # bệnh Coats ở người lớn (võng mạc – mạch máu, bong tiết dịch)
    "6185": "msk",    # vỡ chuôi khớp háng nhân tạo — thất bại mỏi của implant
    "3147": "msk",    # rò động–tĩnh mạch do chấn thương ở chi (mạch máu – cơ xương)
    "3145": "nhi",    # chấn thương tụy kín ở trẻ (chấn thương – tiêu hóa nhi)
    "1940": "bung",   # sỏi sót/tái phát & sỏi rơi sau cắt túi mật (gan mật)
    "3097": "bung",   # hội chứng Zinner (tiết niệu – sinh dục nam)
    "1792": "bung",
    "1793": "nhi",
    "1779": "nhi",
    "1848": "canthiep",
    "1840": "bung",
    "1842": "tim",
    "1920": "nguc",   # tràn dịch màng phổi ác tính: IPC vs talc pleurodesis
    "1473": "mat",    # viêm xoang nấm xâm lấn cấp lan hốc mắt (AIFS)
    "3094": "tim",   # u nhầy tim thể gia đình & Carney complex
    "1980": "bung",  # dự phòng nhiễm trùng cơ hội sau ghép tạng
    "6162": "tim",
    "3076": "thankinh",
    "3091": "thankinh",  # coil hóa phối hợp thiết bị nội túi Contour (CoCoJaMBO)
    "3079": "nhi",
    "3084": "bung",
    "1884": "tim",    # thủng vách liên thất sau NMCT cấp
    "1880": "dauco",  # suy cận giáp vĩnh viễn sau cắt tuyến giáp (đầu cổ – chuyển hóa calci)
    "1882": "mat",    # phù hoàng điểm do prostaglandin sau phaco (hoàng điểm – glôcôm)
    "6163": "bung",   # viêm đĩa đệm + phình ĐMC nhiễm khuẩn (mạch bụng, người lớn)
    "6164": "dauco",  # u nhú đảo ngược tái phát sau mổ (mũi xoang, người lớn)
    "1900": "tim",    # bóc tách động mạch vành tự phát (SCAD)
    "1936": "bung",   # tụ máu bao cơ thẳng bụng (thành bụng)
    "1872": "bung",   # thoát vị Littre – túi thừa Meckel trong túi thoát vị
    "3103": "bung",   # rò trực tràng – niệu đạo sau xạ trị tiền liệt tuyến
    "3134": "bung",   # hẹp niệu đạo sau xạ trị tiền liệt tuyến (tiết niệu)
    "1464": "mat",    # toxocariasis nội nhãn ở người lớn (võng mạc – dịch kính)
    "1739": "nhi",    # cai sonde tiểu & TWOC ở trẻ (tiết niệu nhi)
    "1953": "vuspk",  # thai lưu muộn — quy trình tìm nguyên nhân (sản khoa)
    "1948": "thankinh",  # co giật & động kinh sau huyết khối xoang tĩnh mạch não
    "1949": "vuspk",     # thai kỳ sau huyết khối xoang tĩnh mạch não (sản khoa – thần kinh)
    "1961": "vuspk",     # phù thai không do miễn dịch — quy trình tìm nguyên nhân (sản khoa)
    "1962": "mat",       # rách thể mi chấn thương & góc rẽ (glôcôm)
    "1854": "nhi",    # màng não tủy trước cùng & tam chứng Currarino ở trẻ
    "3086": "nhi",    # CAUTI ở trẻ
    "3139": "nhi",    # túi phình nhiễm khuẩn nội sọ ở trẻ (mạch máu não nhi)
    "3121": "nhi",    # nhiễm khuẩn mảnh ghép cột sống ở trẻ (cột sống – nhiễm nhi)
    "3127": "bung",   # chảy máu túi tinh (tiết niệu – sinh dục nam)
    "3146": "msk",     # chấn thương ĐM khoeo sau trật khớp gối (cơ xương khớp – mạch)
    "3124": "thankinh",  # coil lồi/di trú vào mạch mẹ sau coil hóa túi phình (can thiệp mạch não)
    "3128": "bung",   # lồng ruột non–non ở người lớn (tiêu hóa – cấp cứu bụng)
    "3153": "bung",   # huyết khối – tắc động mạch thận ghép cấp (ghép tạng – mạch máu)
    "3150": "bung",   # viêm gan E mạn sau ghép gan ở trẻ (ghép tạng – nhiễm)
    "3154": "nhi",    # van niệu đạo sau (PUV) ở trẻ trai
    "3156": "nhi",    # bàng quang thần kinh ở trẻ — thành dày, MRI cột sống
    "3160": "nhi",    # OHS ở trẻ — giảm thông khí do béo phì, tăng áp phổi, tim phải
    "1892": "thankinh",  # theo dõi sau ODS — giai đoạn hồi phục (thần kinh)
    "3135": "nhi",       # rò ống noãn hoàng ra rốn & dây xơ mạc treo Meckel (nhi – tiêu hóa)
    "1946": "bung",   # chèn ép khoang bụng (ACS) — thành bụng/hồi sức
    "3129": "bung",   # IgA tái phát sau ghép thận (ghép tạng – cầu thận)
    "3089": "nhi",    # thiếu B12 sau ileocystoplasty (theo dõi chuyển hóa ở trẻ)
    "3090": "nhi",    # bacteriuria không triệu chứng ở trẻ có bể chứa ruột
    "3099": "msk",    # KHE người lớn & thể sâu (u mô mềm–mạch máu)
    "3100": "nhi",    # quản lý ruột sau mổ ARM (theo dõi chức năng nhi)
    "3101": "thankinh",  # hội chứng CHANTER (opioid, MRI não)
    "3841": "msk",     # chèn ép thần kinh tọa mạn sau chấn thương/mổ
    "3111": "bung",      # thoát vị lỗ trocar sau nội soi (thành bụng – hậu phẫu)
    "3112": "bung",      # gạc sót sau mổ – gossypiboma (ổ bụng – hậu phẫu)
    "1952": "dauco",     # ung thư tuyến giáp trong bướu giáp lạc chỗ (đầu cổ – tuyến giáp)
    "1959": "vuspk",     # TMA sau sinh: HELLP – aHUS – TTP (sản khoa – hồi sức)
    "3113": "thankinh",  # túi phình liên quan dòng chảy/intranidal trong AVM não ở trẻ
    "3131": "dauco",     # hội chứng Horner ở trẻ — đường giao cảm cổ–trung thất (đầu cổ)
    "3426": "mat",       # hội chứng Horner ở người lớn — tam chứng mắt + mạch cảnh (mắt)
    "3842": "msk",       # chèn ép thần kinh mác chung tại cổ xương mác
    "3843": "msk",       # đau thần kinh thẹn & chèn ép ống Alcock (thần kinh ngoại biên – sàn chậu)
    "3844": "msk",       # dị vật sót trong mô mềm chi (gỗ, gai, kính, nhựa)
    "1893": "nguc",      # thoát vị hoành sau cắt thực quản (PEHH / paraconduit hernia)
    "1868": "thankinh",  # động kinh sau xuất huyết não & sau nhồi máu não
    "1460": "mat",       # viêm giác mạc do nấm (Fusarium/Aspergillus/Candida)
    "1991": "mat",       # rò bọng lọc muộn & viêm nội nhãn liên quan bọng (glôcôm – bọng)
    "1992": "mat",       # needling bọng lọc + 5-FU/MMC sau trabeculectomy (glôcôm – bọng)
    "1993": "mat",       # thất bại needling: repeat trab vs van dẫn lưu (Ahmed/Baerveldt)
    "1996": "mat",       # tắc & tụt ống van dẫn lưu glôcôm (tube occlusion/retraction)
    "1461": "mat",       # áp-xe dưới màng xương hốc mắt ở trẻ (Chandler III)
    "1462": "mat",       # sinh trắc & công suất IOL ở mắt đã ghép giác mạc
    "1853": "bung",      # rò – hoại tử tá tràng mảnh ghép sau ghép tụy
    "1928": "vuspk",   # áp-xe cơ chậu ở thai phụ (sản khoa)
    "1930": "vuspk",   # sỏi mật không biến chứng ở thai phụ (sản khoa)
    "1937": "nhi",      # EOS ở trẻ có mẹ viêm màng ối — thời gian kháng sinh
    "1938": "vuspk",    # viêm tụy cấp do sỏi ở thai phụ (sản khoa – tiêu hóa)
    "1860": "nhi",     # chấn thương lách ở trẻ (NOM / SAE / ngưỡng mổ)
    "3140": "bung",    # xuất huyết tiêu hóa sau ghép tụy: giả phình miệng nối / AEF
    "1966": "nguc",    # nhiễm Nocardia ở người ghép tạng: nốt phổi + áp-xe não
    "1867": "nhi",     # táo bón & ứ phân sau kéo trực tràng ở trẻ (Hirschsprung)
    "1987": "nhi",     # NCSE sau đột quỵ ở trẻ (cEEG + Salzburg)
    "1871": "vuspk",
    "1402": "mat",
    "1403": "mat",
    "1404": "mat",
    "1405": "mat",
    "1406": "mat",
    "1407": "mat",
    "1409": "mat",
    "1411": "mat",
    "1412": "mat",
    "1413": "mat",
    "1414": "mat",
    "1415": "mat",
    "1416": "mat",
    "1417": "mat",
    "1418": "mat",
    "1419": "mat",
    "1422": "bung",
    "1423": "thankinh",
    "1424": "mat",
    "1425": "mat",
    "1426": "mat",
    "1427": "mat",
    "1455": "mat",    # anti-VEGF ở mắt đã cắt dịch kính (dược động – dịch kính)
    "1457": "mat",    # glôcôm tế bào ma sau xuất huyết dịch kính
    "1428": "mat",
    "1429": "mat",
    "1431": "mat",
    "1432": "mat",
    "1433": "mat",
    "1434": "mat",
    "1435": "mat",
    "1437": "mat",
    "1441": "mat",
    "1443": "mat",
    "1444": "mat",
    "1446": "mat",
    "1447": "mat",
    "1450": "mat",
    "1451": "mat",
    "1452": "mat",
    "1445": "mat",
    "1453": "mat",
    "1837": "mat",
    "1864": "mat",
    "1603": "vuspk",
    "1612": "vuspk",
    "1617": "thankinh",
    "1619": "vuspk",
    "1629": "dauco",
    "1631": "vuspk",
    "1638": "vuspk",
    "1639": "msk",
    "1641": "thankinh",
    "1642": "vuspk",
    "1643": "mat",
    "1644": "nhi",
    "1645": "vuspk",
    "1648": "bung",
    "1649": "vuspk",
    "1650": "msk",
    "1651": "msk",
    "1652": "msk",
    "1653": "vuspk",
    "1654": "vuspk",
    "1655": "vuspk",
    "1656": "vuspk",
    "1659": "thankinh",
    "1660": "bung",
    "1662": "bung",
    "1666": "bung",
    "1667": "bung",
    "1668": "nhi",
    "1669": "vuspk",
    "1670": "bung",
    "1671": "vuspk",
    "1675": "thankinh",
    "1680": "bung",
    "1681": "vuspk",
    "1682": "nhi",
    "1735": "nhi",
    "1683": "bung",
    "1686": "vuspk",
    "1687": "vuspk",
    "1694": "bung",
    "1695": "canthiep",
    "1696": "thankinh",
    "1697": "thankinh",
    "1699": "thankinh",
    "1700": "thankinh",
    "1701": "nhi",
    "1702": "nhi",
    "1704": "dauco",
    "1705": "nhi",
    "1706": "nhi",
    "1707": "dauco",
    "1708": "dauco",
    "1709": "thankinh",
    "1710": "thankinh",
    "1722": "thankinh",
    "1716": "dauco",
    "1684": "dauco",
    "1685": "msk",
    "1711": "canthiep",
    "1713": "dauco",
    "1718": "msk",
    "1719": "nhi",
    "1749": "nhi",
    "1720": "nhi",
    "1723": "vuspk",
    "1725": "vuspk",
    "1726": "vuspk",
    "1729": "canthiep",
    "1730": "bung",
    "1731": "nhi",
    "1734": "nhi",
    "1751": "nhi",
    "1752": "nhi",
    "1753": "nhi",
    "1754": "nhi",
    "1755": "nhi",
    "1756": "nhi",
    "1757": "nhi",
    "1758": "mat",
    "1761": "dauco",
    "1769": "dauco",
    "1770": "dauco",
    "1775": "thankinh",
    "1776": "nguc",
    "1850": "nhi",   # siêu âm cơ hoành dự báo cai máy ở trẻ sơ sinh/trẻ nhỏ (hồi sức sơ sinh)
    "1851": "nguc",  # hẹp thực quản lành tính sau xạ (biến chứng muộn xạ trị)
    "1852": "nguc",  # rò động mạch chủ–thực quản (AEF, cấp cứu ngực)
    "1790": "bung",
    "1791": "vuspk",
    "1777": "dauco",
    "1764": "dauco",
    "1736": "bung",
    "1737": "bung",
    "1744": "vuspk",
    "1745": "vuspk",
    "1746": "vuspk",
    "1747": "vuspk",
    "1740": "nhi",
    "1778": "nhi",
    "1781": "thankinh",
    "1783": "thankinh",
    "1784": "thankinh",
    "1785": "thankinh",
    "1786": "thankinh",
    "1787": "thankinh",
    "1788": "nguc",
    "1789": "nguc",
    "1794": "vuspk",
    "1796": "vuspk",
    "1797": "thankinh",
    "1798": "thankinh",
    "1799": "nhi",
    "1823": "canthiep",
    "1808": "canthiep",
    "1811": "bung",
    "1812": "nhi",
    "1813": "nhi",
    "1829": "nhi",
    "1830": "nhi",
    "1814": "bung",
    "1817": "bung",
    "1818": "bung",
    "1819": "bung",
    "1820": "bung",
    "1821": "bung",
    "1825": "bung",
    "1828": "thankinh",
    "1822": "canthiep",
    "1831": "canthiep",
    "1832": "canthiep",
    "1833": "canthiep",
    "1834": "canthiep",
    "1839": "bung",
    "1855": "canthiep",
    "1856": "bung",
    "1908": "bung",
    "1912": "bung",
    "1909": "bung",
    "1910": "bung",
    "1913": "bung",
    "1914": "bung",
    "1915": "bung",
    "1916": "bung",
    "3007": "thankinh",
    "3028": "thankinh",
    "3029": "thankinh",
    "3044": "nhi",
    "3045": "nhi",
    "3053": "nhi",
    "3059": "thankinh",
    "3061": "bung",
    "3062": "nhi",
    "3065": "nhi",
    "3066": "dauco",
    "3064": "canthiep",
    "1918": "bung",
    "1919": "bung",
    "3072": "nhi",
    "3073": "nhi",
    "3074": "nhi",
    "3075": "nhi",
    "3078": "bung",
    "3840": "msk",
    "3845": "msk",        # bàn chân Charcot cấp (cơ xương khớp – bàn chân đái tháo đường)
    "6100": "nhi",
    "6106": "nhi",
    "6109": "nhi",
    "6122": "nhi",
    "6123": "nhi",
    "6124": "nhi",
    "6126": "nhi",
    "6127": "nhi",
    "6128": "nhi",
    "6129": "nhi",
    "6130": "nhi",
    "6131": "nhi",
    "6132": "nhi",
    "6133": "nhi",
    "6135": "nhi",
    "6136": "nhi",
    "6137": "nhi",
    "6142": "nhi",
    "6700": "nhi",
    "6702": "nhi",
    "6703": "nhi",
    "6704": "nhi",
    "6705": "nhi",
    "6708": "nhi",        # hẹp động mạch thận do xạ ở trẻ
    "6709": "tim",        # hẹp tĩnh mạch chậu–đùi do xạ (mạch máu – can thiệp)
    "3095": "canthiep",   # tổn thương ĐM đùi–chậu sau can thiệp nội mạch ở trẻ
    "1845": "nhi",        # bàng quang thần kinh ở trẻ dị tật tủy sống
    "6159": "nhi",        # rò khí quản – động mạch không tên ở trẻ
    "3122": "bung",       # huyết khối tĩnh mạch thận ghép cấp (ghép tạng – mạch máu)
    "3123": "canthiep",   # tắc mạch khí y sinh (cấp cứu can thiệp – biến chứng thủ thuật)
    "3125": "canthiep",   # chèn ép khoang cấp ở trẻ sau chọc mạch/chấn thương chi
    "3126": "canthiep",   # dị vật catheter/mảnh dụng cụ di trú trong lòng mạch ở trẻ
    "3132": "nhi",        # biến chứng lỗ thông ACE (appendicostomy/Malone) ở trẻ
    "3133": "nhi",        # MRI sàn chậu sau mổ ARM (neorectum, cơ nâng, ROOF)
    "1771": "nhi",        # CLABSI/CRBSI ở trẻ (nhiễm khuẩn – thiết bị)
    "1982": "bung",       # tiêu chảy muối mật sau cắt hồi tràng (tiêu hóa)
}

# Rà tay 2026-11: bài Tai–Mũi–Họng nằm lẫn ở Mắt / Thần kinh → Đầu Cổ (TMH)
RECLASS = {
    "947": "nguc",  # viêm phổi RSV/cúm ở người ghép tạng (dải 9xx là IR, bài này thuộc Ngực)
    "205": "dauco", "208": "dauco", "230": "dauco", "233": "dauco", "235": "dauco",
    "236": "dauco", "237": "dauco", "238": "dauco", "244": "dauco",
    "478": "dauco", "497": "dauco", "1649": "spk", "558": "msk",
    # Ưu tiên chuyên ngành MẮT: bài có tổn thương mắt chính (kể cả nhi khoa / thần kinh - nhãn khoa)
    "1641": "mat", "3018": "mat", "3021": "mat", "6104": "mat",
    "6106": "mat", "6131": "mat", "6132": "mat", "658": "mat", "1422": "mat",
    "276": "mat", "278": "mat", "279": "mat",
    # bài vật lý/protocol liều (đi cùng nhóm 932/935/937)
    "9420": "canthiep", "9421": "canthiep", "9422": "canthiep", "9424": "canthiep", "1679": "msk", "3054": "nhi", "3023": "dauco", "3046": "dauco", "3050": "dauco",
    # 972 là chủ đề chẩn đoán/hình ảnh tuyến giáp – trung thất (không phải can thiệp) → Đầu Cổ
    "972": "dauco",
}
# Bài "Vú & SPK" cũ → tách: Vú (breast) vs Sản – Phụ khoa
BREAST_TOKENS = {"vu", "num-vu", "hach-nach", "ho-nach", "tuyen-vu", "implant-nguc"}
BREAST_TITLE = r"vú|breast|implant|bi-rads|nhũ|pash|bia-alcl|mammo"


def split_vuspk(uid, tags, title):
    if uid == "500":            # bài tổng quan chung cho cả 2 chuyên khoa
        return "spk"
    toks = set(re.findall(r"vung:([A-Za-z0-9_.-]+)", tags))
    if toks & BREAST_TOKENS or re.search(BREAST_TITLE, title, re.I):
        return "vu"
    return "spk"


VUNG_SPEC = {
    # mắt
    "vong-mac": "mat", "hac-vong-mac": "mat", "vong-mac-hac-mac": "mat", "mat": "mat",
    "hoc-mat": "mat", "nhan-cau": "mat", "nhan-cau-hoc-mat": "mat", "hoang-diem": "mat",
    "giac-mac": "mat", "gai-thi": "mat", "than-kinh-thi": "mat", "the-thuy-tinh": "mat",
    "tien-phong": "mat", "goc-tien-phong": "mat", "hac-mac": "mat", "be-mat-nhan-cau": "mat",
    "cung-mac": "mat", "o-mat": "mat", "mi": "mat", "the-mi": "mat", "dich-kinh": "mat",
    # đầu cổ
    "dau-mat-co": "dauco", "xuong-mat": "dauco", "so-mat": "dauco", "ham-mat": "dauco",
    "ham-duoi": "dauco", "loi-cau-ham-duoi": "dauco", "xuong-ham": "dauco",
    "khop-thai-duong-ham": "dauco", "mui": "dauco", "xoang": "dauco", "tuyen-giap": "dauco",
    "tuyen-bot": "dauco", "tuyen-mang-tai": "dauco", "tuyen-nuoc-bot": "dauco",
    "xuong-thai-duong": "dauco", "xuong-da": "dauco", "tai-giua": "dauco", "tai-trong": "dauco",
    "tai": "dauco", "oc-tai": "dauco", "ong-tai-ngoai": "dauco", "ong-tai-trong": "dauco",
    "co": "dauco", "co-sau": "dauco", "co-canh": "dauco", "mach-co": "dauco",
    "mach-co-dau-co": "dauco", "dau-co": "dauco", "hong": "dauco", "hau-mieng": "dauco",
    "thanh-quan": "dauco", "duong-nuot": "dauco", "duong-tho-tren": "dauco",
    "clivus": "dauco", "xuong-cham": "dauco",
    # tim
    "tim": "tim", "tim-phai": "tim", "cotim": "tim", "vanh": "tim", "van-tim": "tim",
    "mach-tim": "tim", "mong-tim": "tim", "dong-mach-chu-nguc": "tim", "mang-tim": "tim",
    # ngực
    "phoi": "nguc", "phe-quan": "nguc", "trung-that": "nguc", "long-nguc": "nguc",
    "thanh-nguc": "nguc", "mang-phoi": "nguc", "mong-phoi": "nguc", "hoanh": "nguc",
    "co-hoanh": "nguc", "khi-quan": "nguc", "duong-tho": "nguc", "mach-nguc": "nguc",
    "ron-phoi": "nguc", "dong-mach-phoi": "nguc",
    # vú & sản phụ khoa
    "vu": "vuspk", "num-vu": "vuspk", "tu-cung": "vuspk", "co-tu-cung": "vuspk",
    "buong-tu-cung": "vuspk", "seo-tu-cung": "vuspk", "eo-tu-cung": "vuspk",
    "tu-cung-phan-phu": "vuspk", "buong-trung": "vuspk", "phan-phu": "vuspk",
    "thai": "vuspk", "thai-nhi": "vuspk", "thai-ky": "vuspk", "nao-thai": "vuspk",
    "than-thai": "vuspk", "banh-nhau": "vuspk", "nhau-thai": "vuspk", "am-dao": "vuspk",
    "am-ho": "vuspk", "sinh-duc": "vuspk", "sinh-duc-nu": "vuspk", "sinh-mon": "vuspk",
    "san-chau": "vuspk", "day-chau": "vuspk", "manh-oi": "vuspk", "roi": "vuspk",
    "tieu-khung": "vuspk", "chau": "vuspk", "hach-chau": "vuspk", "ho-nach": "vuspk",
    "hach-nach": "vuspk", "duong-vat": "vuspk",
    # bụng – tiêu hóa – gan mật – tụy – tiết niệu
    "gan": "bung", "duong-mat": "bung", "duong-mat-trong-gan": "bung", "gan-mat": "bung",
    "tui-mat": "bung", "tuy": "bung", "tuy-ta-trang": "bung", "ta-trang": "bung",
    "lach": "bung", "ruot": "bung", "ruot-non": "bung", "ruot-thua": "bung",
    "dai-trang": "bung", "da-day": "bung", "thuc-quan": "bung", "phuc-mac": "bung",
    "hau-phuc-mac": "bung", "o-bung": "bung", "o-bung-tren": "bung", "tieu-hoa": "bung",
    "ong-tieu-hoa": "bung", "mach-cua": "bung", "tm-cua": "bung", "tm-gan": "bung",
    "tinh-mach-cua": "bung", "DMC-bung": "bung", "dong-mach-chu-bung": "bung",
    "dong-mach-chu": "bung", "dong-mach-chau": "bung", "tinh-mach-chu-duoi": "bung",
    "tm-chu-duoi": "bung", "than": "bung", "than-ghep": "bung", "tiet-nieu": "bung",
    "nieu-quan": "bung", "bang-quang": "bung", "nieu-dao": "bung",
    "tuyen-tien-liet": "bung", "tien-liet-tuyen": "bung", "truc-trang": "bung",
    "hau-mon": "bung", "truc-trang-hau-mon": "bung", "ho-chau": "bung", "bung": "bung",
    "ben-bung": "bung", "thanh-bung": "bung", "ron-bung": "bung", "sau-phuc-mac": "bung",
    "quanh-manh-ghep": "bung", "dong-mach-gan": "bung", "dong-mach-than": "bung",
    "tinh-mach-lach": "bung", "chuyen-hoa-lipid": "bung", "bung-tiet-nieu": "bung",
    # thần kinh
    "nao": "thankinh", "nao-that": "thankinh", "so-nao": "thankinh", "vo-nao": "thankinh",
    "tieu-nao": "thankinh", "than-nao": "thankinh", "nao-tuy": "thankinh",
    "nen-so": "thankinh", "goc-cau-tieu-nao": "thankinh", "mach-nao": "thankinh",
    "tuy-song": "thankinh", "ong-song": "thankinh", "cot-song": "thankinh",
    "tu": "thankinh", "thoat-vi": "thankinh", "tuyen-yen": "thankinh", "ho-yen": "thankinh",
    "cuong-tuyen-yen": "thankinh", "giao-thoa": "thankinh", "xoang-tinh-mach": "thankinh",
    "xoang-hang": "thankinh", "hach-canh-dmc": "thankinh", "quanh-nao-that": "thankinh",
    "chat-trang": "thankinh", "dam-roi": "thankinh", "dam-roi-canh-tay": "thankinh",
    "than-kinh-ngoai-bien": "thankinh", "ban-cau-dai-nao": "thankinh",
    # cơ xương khớp
    "xuong": "msk", "xuong-tre-em": "msk", "co-xuong": "msk", "co-xuong-khop": "msk",
    "co-xuong-khop-nhi": "msk", "khop": "msk", "co-chan": "msk", "chi-tren": "msk",
    "chi-duoi": "msk", "vai": "msk", "cung-cut": "msk", "xuong-cut": "msk",
    "mo-mem": "msk", "phan-mem": "msk", "da-mo-mem": "msk", "cot-song-that-lung": "msk",
    "tuy-that-lung": "msk", "duoi-ngua": "msk", "xuong-dai": "msk", "xuong-don": "msk",
    "suon": "msk", "dinh-suon": "msk", "khung-chau": "msk", "khop-hang": "msk",
    "khop-goi": "msk", "khop-vai": "msk", "cot-song-cung-cut": "msk",
}
# tag có hậu tố "-nhi" nhưng vùng là của người lớn: bỏ hậu tố rồi tra lại
for _k in list(VUNG_SPEC):
    if _k.endswith("-nhi"):
        VUNG_SPEC.setdefault(_k[:-4], VUNG_SPEC[_k])

SUB_SPEC = [
    ("mat", r"\beye\b|ophthalm"),
    ("vuspk", r"obgyn|breast|gyn|obstetric|sản|vú"),
    ("thankinh", r"neuro"),
    ("nguc", r"\bchest\b|thorac|hô hấp"),
    ("bung", r"abdom|\bGI\b|gastro|hepat|genitourin|transplant|tiêu hóa|gan mật|niệu"),
    ("msk", r"musculoskelet|\bMSK\b|orthop|cơ xương"),
    ("dauco", r"head[_ &]?neck|\bENT\b|otol|salivary|thyroid|tai mũi họng|đầu cổ"),
    ("tim", r"cardi|tim mạch"),
    ("canthiep", r"\bIR\b|interventional|can thiệp"),
    ("nhi", r"pediat|paediat|\bnhi\b|sơ sinh"),
]


def spec_for(uid, tags, title=""):
    """Phân loại chuyên mục: ID 3 số theo dải; ID 4 số theo bảng đã rà / tag vùng / subspecialty.
    Sau cùng tách "vú" ↔ "sản – phụ khoa" (trước đây gộp chung "Vú & SPK")."""
    uid = str(uid)
    if uid in RECLASS:
        spec = RECLASS[uid]
    elif len(uid) <= 3:
        spec = spec_of(uid)
    elif uid in CLASSIFY_4D:
        spec = CLASSIFY_4D[uid]
    elif uid in SPEC_OVERRIDE:
        spec = SPEC_OVERRIDE[uid]
    elif uid.startswith("6"):
        spec = "nhi"
    else:
        spec = ""
        for tok in re.findall(r"vung:([A-Za-z0-9_.-]+)", tags):
            if tok in VUNG_SPEC:
                spec = VUNG_SPEC[tok]
                break
    if spec == "vuspk":
        spec = split_vuspk(uid, tags, title)
    return spec


def frontmatter(path):
    t = Path(path).read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)", t, re.S)
    fm, body = m.group(1), m.group(2)
    out = {}
    for key in ("unit_id", "subspecialty", "tags", "certainty"):
        mm = re.search(rf"^{key}:\s*(.*)$", fm, re.M)
        out[key] = (mm.group(1).strip().strip('"') if mm else "")
    h1 = re.search(r"^#\s+(.+)$", body, re.M)
    out["h1"] = h1.group(1).strip() if h1 else Path(path).parent.name
    out["body"] = body  # để dựng mô tả thẻ bằng describe() (hub_desc)
    imgs = re.findall(r"!\[.*?\]\((images/[^)\s]+)\)", body)
    out["thumb"] = next((i for i in imgs if (Path(path).parent / i).exists()), "")
    return out


def cdn_base():
    if cdn is not None:
        b = (cdn.load().get("base") or "").rstrip("/")
        if b:
            return b
    return "https://img.matcauvong.com"


def thumb_of(uid, slug, fm):
    """Tên file thumbnail trong `<slug>/images/` (chỉ ảnh ĐÃ lên CDN), '' nếu không có.

    Ưu tiên ảnh đã biên tập (hub_thumbs.json), thiếu thì lấy ảnh đầu của lesson.md.
    Hub không bao giờ dùng src tương đối → ảnh chưa upload R2 thì bỏ (không có thumb).
    """
    def ok(fn):
        return bool(fn) and "/" not in fn and (cdn is None or bool(cdn.public_url(f"{slug}/images/{fn}")))

    fn = HUB_THUMBS.get(uid, "")
    if ok(fn):
        return fn
    t = (fm.get("thumb") or "").strip()
    if t.startswith("images/") and t.count("/") == 1:
        cand = t[len("images/"):]
        if ok(cand):
            return cand
    return ""


def curated_copy(index_text):
    """Tiêu đề/mô tả đã biên tập trong các thẻ hiện có (neo bằng class ctitle).

    Đọc được cả hai đời thẻ: `<div class="card">` (hub cũ, có thumbnail) và
    `<li class="card">` (hub gọn hiện tại).
    """
    cards = {}
    for b in re.split(r'(?=<(?:div|li) class="card")', index_text):
        if not b.startswith(('<div class="card"', '<li class="card"')):
            continue
        m = (re.search(r'class="ctitle"[^>]*href="/([^/"]+)/"', b)
             or re.search(r'view\.html\?b=([^&]+)&', b))
        if not m:
            continue
        d = m.group(1)
        mt = re.search(r'class="ctitle"[^>]*>([^<]*)</a>', b)
        if mt:  # định dạng hub mới: neo bằng class ctitle
            mt_text = html.unescape(mt.group(1))
        else:  # định dạng thẻ cũ (trước hub mới): link tiêu đề là anchor có text
            links = re.findall(r'<a href="[^"]+">([^<]*)</a>', b)
            mt_text = next((t for t in links if t and t not in ("Bài học", "Nguồn")), "")
            mt_text = html.unescape(mt_text)
        if mt_text in ("Bài học", "Nguồn"):
            mt_text = ""
        mp = re.search(r'<p>(.*?)</p>', b, re.S)
        mi = re.search(r'<img[^>]+src="([^"]+)" alt="([^"]*)"', b)
        cards[d] = {"title": mt_text,
                    "desc": mp.group(1) if mp else "",
                    "img": (mi.group(1), html.unescape(mi.group(2))) if mi else None}
    return cards


def build_page():
    root = Path(".")
    # Chỉ nhận bài "hoàn chỉnh" (có lesson.md + sources.md theo bất biến repo);
    # bài đang viết dở (chưa có sources.md) sẽ không lên hub tới khi hoàn tất.
    dirs = sorted(d for d in os.listdir(".")
                  if re.match(r"^\d{3,4}-", d) and (root / d / "lesson.md").exists()
                  and (root / d / "sources.md").exists())
    old = root.joinpath("index.html").read_text(encoding="utf-8") if root.joinpath("index.html").exists() else ""
    keep = curated_copy(old)

    recs, card_html, unclassified = [], [], []
    thumbs = {}
    for d in dirs:
        fm = frontmatter(f"{d}/lesson.md")
        tags = [t.strip() for t in fm["tags"].strip("[]").split(",") if t.strip()]
        uid = fm["unit_id"]
        k = keep.get(d, {})
        title = k.get("title") or fm["h1"]
        spec = spec_for(uid, fm["tags"], title)
        if not spec:
            unclassified.append(uid)
        cert = CERT_LABEL.get(fm["certainty"], fm["certainty"])
        # Mô tả: 26 bài primary_pattern giữ câu PATTERN_DESC (khớp meta); 1.274 bài còn
        # lại lấy câu describe() của trang bài, cắt ≤120 ký tự (xem hub_desc).
        if d in PATTERN_DESC:
            desc = html.escape(PATTERN_DESC[d])
        else:
            desc = html.escape(hub_desc(fm["body"])) or k.get("desc") or OV_DESC
        # Chỉ giữ tag dùng để LỌC (chiều 1–4 + điểm/RADS); vung:* không lọc nên bỏ
        # khỏi HTML — tra cứu vẫn khớp qua tiêu đề/mô tả. Prefix 1 ký tự
        # (p:/a:/t:/s:) để HTML nhẹ hơn; JS giải mã lại trong hub.
        filt = " ".join(PFX[t.split(":", 1)[0]] + ":" + t.split(":", 1)[1]
                        for t in tags if t.split(":", 1)[0] in PFX)
        # Thẻ gọn: 1 link (không lặp slug cho ảnh/Bài học), không data-search
        # (JS dựng chuỗi tìm từ chính chữ trong thẻ), không thumbnail.
        card_html.append(
            f'<li class="card" data-id="{html.escape(uid)}" data-spec="{spec}" '
            f'data-t="{html.escape(filt)}"><a class="ctitle" href="/{d}/">{html.escape(title)}</a>'
            f'<div class="meta">{html.escape(uid)} · {spec.upper()} · {html.escape(cert)}</div>'
            f'<p>{desc}</p></li>')
        recs.append((uid, tags))
        # Thumbnail: KHÔNG nhúng <img> vào HTML tĩnh (~262 B/thẻ); chỉ ghi tên file
        # vào bản đồ uid→file (JSON gọn, ~65 KB) để JS chèn ảnh khi thẻ tới gần viewport.
        # Giá trị `^stem` = dùng biến thể 400 px `thumbs/<slug>/<stem>.webp` trên CDN
        # (nhẹ hơn ~10× ảnh gốc); không có tiền tố `^` = ảnh gốc `<slug>/images/<file>`.
        th = thumb_of(uid, d, fm)
        if th:
            var = HUB_VARIANTS.get(uid)
            if var and var.get("src") == f"{d}/images/{th}":
                thumbs[uid] = "^" + th.rsplit(".", 1)[0]
            else:
                thumbs[uid] = th

    if unclassified:
        print("BUILD_INDEX FAIL: chưa phân loại chuyên mục cho:", ", ".join(unclassified))
        print("  → thêm ID vào CLASSIFY_4D trong tools/build_index.py (hoặc gắn tag vung: hợp lệ)")
        return None, 0, 0, []

    present = sorted({s for _, tags in recs for t in tags
                      for s in ([t.split(":", 1)[1]] if t.startswith("score:") else [])})
    # Chip điểm/RADS (813 nút) do JS dựng từ data-t lúc mở trang — bỏ khỏi HTML
    # tĩnh (~54 KB). Yêu cầu: chips vẫn đủ, thứ tự REQUIRED trước, còn lại A→Z.
    tabs = "".join(f'<button class="tab{" on" if not v else ""}" data-spec="{v}">{lab}</button>'
                   for v, lab in TABS)

    page = Path("tools/hub_template.html").read_text(encoding="utf-8")
    # JSON nhúng trong <script>: escape `<` để không thể đóng thẻ sớm.
    thumbs_json = json.dumps(thumbs, ensure_ascii=False, separators=(",", ":"),
                             sort_keys=True).replace("<", "\\u003c")
    page = (page.replace("__TABS__", tabs)
                .replace("__CARDS__", "\n".join(card_html))
                .replace("__THUMBS__", thumbs_json).replace("__CDNBASE__", cdn_base())
                .replace("__N__", str(len(card_html))))
    return page, len(card_html), len(present), present


def main(argv=None):
    import sys
    argv = sys.argv[1:] if argv is None else argv
    page, ncards, nchips, present = build_page()
    if page is None:
        return 1
    target = Path("index.html")
    if "--check" in argv:
        cur = target.read_text(encoding="utf-8") if target.exists() else ""
        if cur != page:
            print("BUILD_INDEX FAIL: index.html KHÔNG khớp tools/hub_template.html")
            print("  → chạy: python3 tools/build_index.py  (và không sửa tay index.html)")
            return 1
        print(f"BUILD_INDEX OK: index.html khớp template ({ncards} thẻ, {nchips} chips)")
        return 0
    target.write_text(page, encoding="utf-8")
    print(f"index.html: {ncards} thẻ, {nchips} chips, score tags: {present}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
