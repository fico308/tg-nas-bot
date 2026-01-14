Telegram sync to NAS

同步telegram的文件到NAS上

1. bot 运行在 nas 的 docker 容器中，并挂载 nas 的文件夹，需要支持配置 socks5 代理
2. 任何人发送给该 bot 的 **video** 文件，bot 会自动下载到挂载目录（按 chat 分目录），并在下载完成后回一条通知消息
3. 运行需要配置：
   - BOT_TOKEN：bot token（必填）
   - API_ID / API_HASH：Telegram API 凭证（Telethon 需要，用于下载大文件）
   - DOWNLOAD_DIR：下载目录（默认 downloads）
   - MIN_SIZE_BYTES：最小视频大小（字节，默认 0）
   - MAX_CONCURRENT_DOWNLOADS：同时下载并发数（默认 1）
