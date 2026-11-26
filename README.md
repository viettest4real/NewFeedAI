# 📡 daily-radar — Trợ lý tổng hợp Tin tức Công nghệ, AI & Việc làm 12 giờ (0đ)

> **Cài đặt tự động trên Windows chỉ bằng 1 dòng lệnh PowerShell:**
>
> ```powershell
> irm https://raw.githubusercontent.com/<OWNER>/<REPO>/main/install.ps1 | iex
> ```
>
> *(Sau khi push/fork repo này lên GitHub cá nhân, hãy thay `<OWNER>/<REPO>` bằng tên tài khoản và tên repository của bạn — ví dụ `nguyenvana/daily-radar` — trong lệnh trên và trong dòng `$DefaultRepoUrl` ở đầu file `install.ps1`.)*
>
> **Hoặc nếu bạn đã tải/clone mã nguồn về máy:**
>
> ```powershell
> powershell -ExecutionPolicy Bypass -File .\install.ps1
> ```

---

## ✨ Tính năng nổi bật

- **Chi phí 0đ hoàn toàn:** Dùng Google Gemini Free Tier (`gemini-2.5-flash`), tự động dự phòng sang Groq / OpenRouter `:free` khi chạm giới hạn, chạy tự động qua GitHub Actions hoặc Windows Task Scheduler.
- **Nhẹ & tối ưu token:** Không dùng database hay framework nặng; lọc trùng URL trong 7 ngày (`data/seen_items.json`), lọc điểm tối thiểu và cắt tóm tắt còn tối đa 200 ký tự trước khi gom **toàn bộ tin trong 12 giờ vào 1 lần gọi AI duy nhất** (tối đa 2 batch nếu vượt 60 mục).
- **Gợi ý hành động có điều kiện (`action_hint`):** AI đọc hồ sơ cá nhân của bạn trong `config/context_profile.txt` và **chỉ sinh gợi ý hành động** khi tin/việc làm liên quan trực tiếp đến công việc của bạn. Với tin công nghiệp chung, AI trả về `null` và hệ thống tự ẩn dòng gợi ý để bản tin luôn gọn sạch.
- **Chịu lỗi độc lập (Fault-Tolerant):** Một trang bị lỗi mạng, đổi HTML hoặc giới hạn tần suất sẽ chỉ ghi cảnh báo rồi bỏ qua, không làm gián đoạn các nguồn còn lại.
- **Hỗ trợ tiếng Việt chuẩn UTF-8 trên Windows:** Ép `PYTHONUTF8=1` và UTF-8 xuyên suốt PowerShell, Task Scheduler, Discord Webhook và Telegram Bot.

---

## 📰 Ví dụ bản tin 12 giờ sau khi AI xử lý

```text
📡 Radar 12h - Sáng 26/11

🎯 VIỆC LÀM GAME / IT TẠI HÀ NỘI
🔴 [KHẨN] [Hà Nội] Senior Unity Developer - Studio Game Mobile
• Tuyển dụng Unity/C# làm việc tại Cầu Giấy, tối ưu gameplay & hiệu năng mobile.
• Yêu cầu từ 3 năm kinh nghiệm Unity, ưu tiên biết tích hợp SDK và CI/CD.
💡 Gợi ý: Phù hợp trực tiếp với stack Unity/C# tại Hà Nội của bạn — nên xem JD và ứng tuyển sớm.
🔗 https://www.linkedin.com/jobs/view/...

🤖 TIN AI MỚI NHẤT & REPO NỔI BẬT
🔥 Ra mắt unity-mcp-bridge — MCP Server kết nối AI Agent với Unity Editor
• Cho phép Agent đọc Console log, kiểm tra Scene và chạy EditMode/PlayMode test tự động.
💡 Gợi ý: Có thể thử cài repo này để rút ngắn thời gian debug và viết test Unity hằng ngày.
🔗 https://github.com/example/unity-mcp-bridge

📌 Google phát hành báo cáo xu hướng AI doanh nghiệp quý IV
• Tổng hợp tỷ lệ ứng dụng LLM trong các tập đoàn tài chính và thương mại điện tử.
🔗 https://news.ycombinator.com/item?id=...
(Lưu ý: Tin chung không gắn gợi ý thừa vì action_hint = null)

🚀 ĐỘT PHÁ CÔNG NGHỆ & GAME TECH
📌 80 Level chia sẻ kỹ thuật tối ưu shader ánh sáng cho thiết bị di động
• Giảm đáng kể draw call và overdraw trên GPU tầm trung bằng baked lightmap kết hợp custom pass.
🔗 https://80.lv/articles/...
```

---

## 🗂️ Cấu trúc thư mục

```text
daily-radar/
├── .github/workflows/digest.yml  # Chạy tự động 07:00 & 19:00 UTC+7 trên GitHub Actions
├── config/
│   ├── sources.yaml              # Danh sách nguồn tin, API, từ khóa & ngưỡng lọc (bật/tắt dễ dàng)
│   └── context_profile.txt       # Hồ sơ cá nhân để AI quyết định khi nào tạo gợi ý hành động
├── data/
│   └── seen_items.json           # Lưu URL đã gửi để tránh trùng, tự động dọn mục quá 7 ngày
├── src/
│   ├── models.py                 # Pydantic schema (RawItem, DigestItem, DigestResponse)
│   ├── storage.py                # Chuẩn hóa URL + hash SHA-256 + tự xóa dữ liệu cũ > 7 ngày
│   ├── fetchers/                 # Bộ thu thập theo chuẩn BaseFetcher (RSS, GitHub, HF, Jobs)
│   ├── processor/                # Bộ lọc 0-token, prompt hồ sơ cá nhân & Gemini/Groq client
│   └── notifiers/                # Discord Webhook (<1900 ký tự) & Telegram HTML (<3900 ký tự)
├── tests/test_pipeline.py        # Unit test kiểm tra lọc trùng, pre-filter & parse JSON
├── main.py                       # CLI (--dry-run, --test-notify, --max-items)
├── install.ps1                   # Cài đặt 1 dòng trên Windows + Wizard cấu hình tiếng Việt
└── uninstall.ps1                 # Gỡ tác vụ Task Scheduler & .venv sạch sẽ
```

---

## 🔧 Hướng dẫn cấu hình chi tiết

### 1. Lấy các khóa miễn phí (API Keys & Kênh nhận tin)

| Thành phần | Nơi lấy miễn phí | Biến môi trường trong `.env` / GitHub Secrets |
|---|---|---|
| **Google Gemini (Chính)** | [Google AI Studio](https://aistudio.google.com/apikey) | `GEMINI_API_KEY` (mặc định dùng `gemini-2.5-flash`) |
| **Groq (Dự phòng 1)** | [Groq Console](https://console.groq.com/keys) | `GROQ_API_KEY` *(tùy chọn)* |
| **OpenRouter (Dự phòng 2)** | [OpenRouter Keys](https://openrouter.ai/keys) | `OPENROUTER_API_KEY` *(tùy chọn, mặc định model `:free`)* |
| **Discord Webhook** | Server Settings -> Integrations -> Webhooks | `DISCORD_WEBHOOK_URL` *(hoặc tách riêng `DISCORD_WEBHOOK_JOBS`, `DISCORD_WEBHOOK_AI`, `DISCORD_WEBHOOK_TECH`)* |
| **Telegram Bot** | Nhắn `/newbot` cho `@BotFather` + lấy ID từ `@userinfobot` | `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID` |
| **GitHub Token (Tùy chọn)** | GitHub Actions tự có sẵn; máy local tạo PAT public_repo nếu muốn | `GITHUB_TOKEN` |

### 2. Tùy chỉnh hồ sơ cá nhân (`config/context_profile.txt`)

Mở file `config/context_profile.txt` và sửa mô tả chuyên môn, tech stack, vị trí công việc và thành phố bạn đang quan tâm. AI sẽ dựa trực tiếp vào file này để quyết định mục nào xứng đáng có dòng `💡 Gợi ý:` và mục nào để `null`.

### 3. Bật / tắt nguồn tin & thêm Google Alerts / Email việc làm (`config/sources.yaml`)

Mỗi nguồn đều có cờ `enabled: true` hoặc `enabled: false`:
- **Thêm Google Alerts RSS (Job IT/Game từ các trang tuyển dụng Việt Nam):**
  1. Truy cập [Google Alerts](https://www.google.com/alerts).
  2. Nhập truy vấn, ví dụ: `"Unity Developer" "Hà Nội" (site:itviec.com OR site:topcv.vn OR site:vietnamworks.com)`.
  3. Bấm **Show options** -> ở mục **Deliver to**, chọn **RSS feed** -> bấm **Create Alert**.
  4. Chuột phải vào biểu tượng RSS để copy link `https://www.google.com/alerts/feeds/...`, dán vào mục `Google Alerts` trong `config/sources.yaml` và đổi `enabled: true`.
- **Đọc email thông báo việc làm ITviec / TopCV qua Gmail IMAP (tùy chọn):**
  1. Bật xác minh 2 bước cho tài khoản Google và tạo **App Password** (16 ký tự) tại Google Account -> Security -> App passwords.
  2. Điền `GMAIL_ADDRESS` và `GMAIL_APP_PASSWORD` vào `.env` (hoặc GitHub Secrets).
  3. Đổi `enabled: true` ở mục `Gmail IMAP` trong `config/sources.yaml`.

---

## ☁️ Hướng dẫn chạy 0đ trên GitHub Actions (Khuyên dùng)

1. Đẩy mã nguồn `daily-radar` lên một repository GitHub cá nhân (khuyên dùng **Private repo** nếu bạn bật Gmail IMAP hoặc lưu lịch sử tin đã đọc riêng tư).
2. Vào **Settings -> Secrets and variables -> Actions -> New repository secret**, thêm các secret cần thiết (tối thiểu `GEMINI_API_KEY` và `DISCORD_WEBHOOK_URL` hoặc `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`).
   *(Lưu ý: Nếu chạy `install.ps1` và máy có sẵn GitHub CLI `gh`, trình cài đặt có thể đẩy tự động giúp bạn.)*
3. Vào **Settings -> Actions -> General -> Workflow permissions**, chọn **Read and write permissions** rồi bấm **Save** để workflow có quyền tự commit cập nhật `data/seen_items.json`.
4. Vào tab **Actions -> 12-Hour Daily Radar Digest -> Run workflow** để chạy thử ngay lập tức! Hệ thống sẽ tự động chạy mỗi ngày lúc **07:00 và 19:00 (giờ Việt Nam)**.

---

## 💻 Lệnh CLI & Bảo trì trên Windows

```powershell
# Chạy tổng hợp bản tin đầy đủ (fetch -> lọc -> AI -> gửi thông báo -> lưu seen_items.json)
.\.venv\Scripts\python.exe main.py

# Chạy thử nghiệm: chỉ lấy tối đa 20 tin, in bản tin tiếng Việt ra màn hình, KHÔNG gửi thông báo và KHÔNG lưu lịch sử
.\.venv\Scripts\python.exe main.py --dry-run --max-items 20

# Gửi ngay 1 bản tin mẫu để kiểm tra kết nối Discord / Telegram
.\.venv\Scripts\python.exe main.py --test-notify

# Chạy bộ unit test
.\.venv\Scripts\python.exe -m pytest tests/test_pipeline.py -v

# Gỡ cài đặt tác vụ Windows Task Scheduler & .venv sạch sẽ
powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
```
