# TFT Coach (cá nhân)

Sổ tay huấn luyện Đấu Trường Chân Lý cho tài khoản `sRiOs#vn2`. Chỉ dùng dữ liệu tĩnh của patch và dữ liệu **sau trận** từ API chính thức của Riot. Không overlay, không đọc client, không phân tích đối thủ khi đang chơi.

## Chạy tự động

`.github/workflows/sync.yml` chạy mỗi 3 giờ:

| Bước | Script | Cần key Riot |
|---|---|---|
| Dữ liệu patch (tướng, tộc hệ, đồ, nâng cấp) từ CommunityDragon | `scripts/fetch_static.py` | Không |
| Trận của anh + rank/LP | `scripts/fetch_matches.py` | Có |
| Mẫu bàn cờ top VN2 (làm mới khi có patch mới hoặc sau 3 ngày) | `scripts/fetch_meta.py` | Có |
| Thư viện đội hình, bảng ghép đồ, xoay bài, phân tích trận | `scripts/build_derived.py` | Không |
| Icon | `scripts/build_assets.py` | Không |

Kết quả nằm trong `data/` (được bot commit lại). `data/derived/site.json` là dữ liệu cho trang.

## Key Riot

Repo → **Settings → Secrets and variables → Actions → New repository secret**, tên `RIOT_API_KEY`, giá trị là personal key (App 922519). Đổi key thì chỉ cần sửa secret này.

## Trang

`site/index.html` + `data/derived/site.json` + `data/icons/` → `python scripts/build_site.py _site`. Claude đăng thư mục này thành trang riêng tư trên claude.ai và cập nhật mỗi đêm. Nhận xét từng trận do Claude viết được ghép vào lúc dựng trang (đặt tạm ở `data/reviews/<matchId>.json` trong bản sao của Claude, không lưu trong repo).

Dữ liệu trong repo không chứa tên hay PUUID của người chơi khác (chỉ giữ Riot ID của chủ repo), vì repo có thể để công khai.

## Cấu hình

`config.json`: Riot ID, cụm định tuyến (account `asia`, match `sea`, platform `vn2`), kích thước mẫu meta.
