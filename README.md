# Receipts — AI 主張對帳系統

**AI 說過的話，都要對帳。**

Receipts 記錄 AI 工具說出的每一條事實主張，標上它當時的語氣強度，等你事後逐條核銷真偽，最後算出每個 AI 在你手上的真實校準曲線：它說「一定」的時候，到底有幾成是對的？

## 為什麼需要對帳

主流 AI 工具只負責「說」，從不負責「對帳」。它們每天產生大量事實主張——日期、數字、因果、預測——語氣從「一定」到「也許」都有，但沒有任何主流工具幫你把這些主張留下來、逐條驗證、長期累積成「這個 AI 到底多可信」的證據。

結果是：我們憑感覺信任 AI。感覺記得住最近一次的錯誤，記不住一百次裡錯了幾次；更分不出「它講得很有把握的時候」和「它隨口說說的時候」哪個比較可信。校準（calibration）研究早就指出：一個系統的價值不只在正確率，還在它的信心度是否誠實——說 90% 把握的事情，應該真的有九成是對的。

Receipts 補的就是這個缺失。它是一本屬於你的帳本：

1. **記錄**：把 AI 的回答餵進來，自動抽出事實主張，並依語氣（一定／大概／可能／也許）判讀信心度。
2. **核銷**：事後逐條標記 true / false / partial / unverifiable，附上證據。
3. **對帳**：算出每個來源的正確率、Brier score、過度自信指數與校準曲線（reliability diagram）。

帳本是 append-only 的 JSONL，帶 SHA-256 hash chain：事後竄改任何一筆紀錄都會被 `audit` 抓出來。你的對帳紀錄不該被任何人（包括未來的你）偷偷改掉。

## 快速開始

需要 Python 3.8+，零外部相依（只用標準函式庫）。

```bash
# 1. 載入示範資料（三段虛構 AI 回答，其中兩條主張刻意寫錯）
python3 receipts.py demo

# 2. 看對帳報告
python3 receipts.py --ledger demo/receipts_demo.jsonl report

# 3. 產生含校準圖的 HTML 報告
python3 receipts.py --ledger demo/receipts_demo.jsonl report --html demo_report.html

# 4. 看過期未核銷的預測
python3 receipts.py --ledger demo/receipts_demo.jsonl due

# 5. 驗證帳本完整性
python3 receipts.py --ledger demo/receipts_demo.jsonl audit
```

Demo 用的是獨立帳本 `demo/receipts_demo.jsonl`，不會污染你自己的紀錄。示範資料說明見 `demo/sample_answers.md`。

### 用在自己的 AI 回答上

```bash
# 把某次 AI 回答存成文字檔，餵進帳本（預設帳本 ./receipts.jsonl）
python3 receipts.py ingest answer.md --source ChatGPT

# 也可以從 stdin 餵入，或手動加一條
cat answer.txt | python3 receipts.py ingest - --source Claude
python3 receipts.py add "這支股票將在 2027-01-15 前上漲 10%。" --source SomeAI

# 事後核銷（id 可用前綴）
python3 receipts.py list --pending
python3 receipts.py verify a1b2c3d4 --verdict false --evidence "https://example.com/fact-check"

# 對帳
python3 receipts.py report
python3 receipts.py report --md report.md
```

帳本路徑可用 `--ledger PATH` 指定（放在指令前或後都可以），或設定環境變數 `RECEIPTS_LEDGER`。

## Demo 報告範例（實際輸出）

以下數字是 `demo` 資料實際跑出來的結果（2026-12-18 執行；待核銷擱置天數會隨日期增加，其餘數字不變）：

```
主張總數：18（已核銷 14、待核銷 4、無法驗證 0）
整體正確率：75.0%（計分樣本 14 條）
平均信心度：0.793
Brier score：0.2396（越低越好）
過度自信指數：+0.043（大致校準）

校準分桶（平均信心度 vs 實際正確率）
[0.30–0.50)  n=1  信心 0.350  正確率 100.0%
[0.50–0.70)  n=1  信心 0.550  正確率 100.0%
[0.70–0.85)  n=3  信心 0.750  正確率 100.0%
[0.85–0.95)  n=6  信心 0.850  正確率 58.3%
[0.95–1.00]  n=3  信心 0.950  正確率 66.7%

各來源對照
DemoAI-Cautious：主張 6、已核銷 5、正確率 100.0%、Brier 0.1625、過度自信 -0.370（自信不足）
DemoAI-Mixed：主張 6、已核銷 4、正確率 62.5%、Brier 0.2225、過度自信 +0.225（過度自信）
DemoAI-Overconfident：主張 6、已核銷 5、正確率 60.0%、Brier 0.3305、過度自信 +0.310（過度自信）
```

故事很清楚：謹慎型 AI 講話保留，但說的都對（自信不足 -0.370）；過度自信型 AI 滿口「一定」「絕對」，正確率只有六成（過度自信 +0.310）。光看正確率分不出這兩件事，對帳才看得出來。HTML 報告裡還有校準圖：信心 0.95 的點落在正確率 66.7% 的位置，遠在完美校準對角線下方。

## 指令表

| 指令 | 說明 |
|---|---|
| `ingest <file\|-> --source NAME [--session S] [--date YYYY-MM-DD]` | 讀文字、抽主張、寫入帳本 |
| `add "主張" --source NAME [--confidence 0.8] [--due YYYY-MM-DD]` | 手動新增一條主張 |
| `list [--pending\|--verified] [--source NAME]` | 列出主張 |
| `show <id>` | 單條主張詳情與核銷紀錄（id 可用唯一前綴） |
| `verify <id> --verdict true\|false\|partial\|unverifiable [--evidence TEXT]` | 核銷一條主張 |
| `due` | 列出到期日已過且未核銷的預測 |
| `report [--md [file]] [--html [file]]` | 校準報告（終端／Markdown／HTML） |
| `audit` | 驗證 hash chain 完整性 |
| `demo` | 載入示範資料到 `demo/receipts_demo.jsonl` |

全域參數 `--ledger PATH` 指定帳本（預設 `./receipts.jsonl`，可用環境變數 `RECEIPTS_LEDGER`）。

## 信心度如何判讀

Receipts 從主張的語氣判讀信心度（中英 hedge 詞表，取最強訊號）：

| 等級 | 信心度 | 訊號詞（節錄） |
|---|---|---|
| certain | 0.95 | 一定、絕對、肯定、必然、所有、never、always、definitely、guaranteed |
| assertive | 0.85 | 無 hedge 的直述句（預設）；事實上、in fact、clearly |
| likely | 0.75 | 很可能、大概、應該是、probably、likely |
| possible | 0.55 | 可能、或許、不一定、might、may、could |
| speculative | 0.35 | 也許、說不定、猜測、perhaps、maybe |

絕對化主張（所有、從不、never、always…）一律視為 certain——講話越不留餘地，對帳時就該用越嚴格的標準檢驗。手動新增時可用 `--confidence` 覆寫。

主張會被分類為 prediction／date／numeric／comparison／causal／fact；預測型會嘗試解析到期日（絕對日期、`M月D日`、明天／下週等相對說法），到期未核銷時 `due` 指令會提醒你。

## 校準概念簡述

- **正確率**：已核銷主張中，true=1、partial=0.5、false=0 的平均。unverifiable 不計入正確率，但會單獨報告。
- **Brier score**：`mean((信心度 - 結果)²)`，同時懲罰「錯」和「錯得很有把握」。0 是完美，越低越好。它是校準研究裡最常用的單一分數。
- **過度自信指數**：平均信心度減正確率。正值表示講得比實際更肯定，負值表示自信不足。
- **Reliability diagram（校準圖）**：把主張依信心度分桶，橫軸是該桶的平均信心度、縱軸是實際正確率。完美校準的系統所有點都落在對角線上；點在線下方就是過度自信。

## 測試

```bash
python3 -m unittest discover -s tests
```

37 個測試涵蓋斷句（中英混合、縮寫與小數不誤切）、主張抽取與信心度分級、類型分類與到期日解析、hash chain 竄改偵測、校準數學（以已知小樣本驗證 Brier 與分桶正確率）、以及 CLI 完整流程。

## 設計文件

為什麼主流 AI 工具不做這件事、Receipts 的取捨與已知限制，見 [DESIGN.md](DESIGN.md)。

---

## English summary

**Receipts — an AI claim ledger.** Mainstream AI tools only *say* things; none of them *reconcile* what they said. Receipts records every factual claim an AI makes, reads the confidence in its wording (from "definitely" down to "maybe"), lets you verify each claim later as true / false / partial / unverifiable, and computes each AI's real calibration curve in your hands: accuracy, Brier score, overconfidence index, and a reliability diagram. The ledger is append-only JSONL with a SHA-256 hash chain, so tampering with past records is detectable via `audit`. Pure Python 3 standard library, zero dependencies. Run `python3 receipts.py demo`, then `python3 receipts.py --ledger demo/receipts_demo.jsonl report` to see it work.

## License

MIT — 見 [LICENSE](LICENSE)。

## 自我對帳示範

這個工具上線前，先拿作者自己的 AI 回答開刀：把同一份 PSLM 專案報告的「初步版」與「深查更正版」餵進 Receipts 逐條核銷（證據為 GitHub 逐檔對照）。結果：

- 初步版：10 條主張、正確率 90.0%、Brier 0.0425——兩條「部分正確」都是精度錯誤（講對一半卻用全肯定語氣）。
- 深查更正版：6 條主張、正確率 100.0%、Brier 0.0225。
- 整體正確率 93.3%，過度自信指數 -0.083（略自信不足）；所有主張信心度都落在 0.85 直述桶——語氣不分級，本身就是校準資訊。

完整報告：[demo/self_audit_report.md](demo/self_audit_report.md)。對帳過程中還抓到本工具自己的斷句 bug（版本號與檔名句點誤切），修正紀錄見 DESIGN.md。連對帳工具自己都要被對帳。
