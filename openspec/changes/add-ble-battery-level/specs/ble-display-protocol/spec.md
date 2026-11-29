# Spec Delta

## ADDED Requirements

### Requirement: 電量回報
裝置資訊 SHALL 在協定 1.1 的欄位之後提供 1 byte 的裝置電量：0 到 100 為百分比，255 表示沒有讀值。裝置 MUST NOT 以任何其他值回報電量，在尚未成功讀到電量前 SHALL 回報 255。讀取裝置資訊不需要配對。

#### Scenario: 讀取電量
- **WHEN** 已連線的用戶端讀取裝置資訊，且裝置已讀到電量 73%
- **THEN** 用戶端收到 16 bytes，最後一個 byte 為 73

#### Scenario: 讀不到電量
- **WHEN** 裝置進入外接顯示模式後從未成功讀到電量
- **THEN** 裝置資訊的電量 byte 為 255

### Requirement: 電量更新
裝置在外接顯示模式下 SHALL 在開始廣播前讀取一次電量，之後約每 60 秒更新一次，讓用戶端重新讀取裝置資訊即可取得新值。某次讀取失敗時 SHALL 保留上一次成功的值。裝置不主動通知電量變化。上述更新適用於一般的 characteristic 讀取（ATT Read Request）；以「Read Using Characteristic UUID」（ATT Read By Type）讀取時 MAY 得到先前的值。

#### Scenario: 連線期間電量下降
- **WHEN** 用戶端保持連線，裝置電量由 73% 降到 72%，用戶端在 70 秒後重新讀取裝置資訊
- **THEN** 電量 byte 為 72

#### Scenario: 一次讀取失敗
- **WHEN** 裝置先前讀到 73%，下一次讀取電量失敗
- **THEN** 裝置資訊的電量 byte 仍為 73

## MODIFIED Requirements

### Requirement: 事件能力查詢
支援按鍵事件的裝置 SHALL 回報協定主版號 1 且次版號 1 以上；支援電量回報的裝置 SHALL 回報次版號 2。既有指令、資料與狀態格式，以及裝置資訊原有欄位 SHALL 維持不變。

#### Scenario: 舊用戶端
- **WHEN** 只認得 1.0 的用戶端連到 1.2 裝置並傳送指令
- **THEN** 指令行為與 1.0 相同

#### Scenario: 新用戶端判斷能力
- **WHEN** 用戶端讀到次版號 0
- **THEN** 用戶端可得知該裝置沒有按鍵事件

#### Scenario: 判斷是否有電量
- **WHEN** 用戶端讀到次版號 1 與 15 bytes 的裝置資訊
- **THEN** 用戶端可得知該裝置沒有電量回報
