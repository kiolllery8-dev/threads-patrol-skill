# Threads 海巡

用 Vercel Agent Browser 連接已登入的 Chrome。一頁看 Threads 首頁，另一頁輪替送禮、福委會、品牌自薦與精油的「最近」搜尋。找文程式保存每屏資料，AI Agent 依操作指引判斷需求、核對商品、撰寫留言、按授權發布，以及追蹤回覆。

## 交給你的 AI Agent

把 repo 連結和這句指令交給你的 Agent。

> 請先讀 AGENTS.md，依指引跑一輪唯讀 Threads 海巡，回報需求候選與原文證據。

[AGENTS.md](AGENTS.md) 使用標準 Markdown，任何能讀取專案檔案的 Agent 都能使用。支援 Agent Skills 格式的工具也可透過 [SKILL.md](SKILL.md) 載入。找文工具可由終端機直接執行，模型由你選擇。若 Agent 無法操作終端機或瀏覽器，可以提供已匯出的 JSON 快照讓它審閱。

## 找文環境

- Python 3.11 以上與 Vercel Agent Browser 0.45.0。可用 `npm install -g agent-browser@0.45.0` 安裝 CLI。
- 準備一個有 CDP 的 Chrome 實例，使用獨立持久化 profile。先親自到 `https://www.threads.net/` 登入，確認可在該瀏覽器開啟 Threads。CDP 使用本機介面或受控私有連線。
- 下載或 clone 此 repo，從專案根目錄執行下方指令。部署到既有海巡環境時，沿用該帳號既有的紀錄位置。

## 執行一輪唯讀找文

```bash
python scripts/discover.py --cdp http://127.0.0.1:9222 --session threads-patrol --output runs/demo-001.json "交換禮物 推薦" "交換禮物 500" "交換禮物 自薦" "福委會 送禮" "福委會 廠商" "送禮 歡迎品牌自薦" "各行各業 曝光" "品牌曝光 歡迎自介" "精油"
```

每輪使用不同的輸出檔名。同一登入瀏覽器每次只跑一輪。找文結束會關閉該輪新開的兩個分頁，保留原登入瀏覽器。Threads 若將 `.net` 導向 `.com`，工具會繼續核對實際頁面、搜尋詞與最近排序。若地區版網頁使用 `.com`，也可傳入 `--origin https://www.threads.com`。

## 審閱結果與後續處理

請向 Agent 提供品牌身分、私有商品來源、紀錄位置，以及本次操作授權。海巡依 [搜尋主題](references/topics.json) 與 [選品、留言及追蹤流程](references/workflow.md) 執行。預設只做搜尋、查證及草稿，獲得有效的發布授權後才操作留言框。
