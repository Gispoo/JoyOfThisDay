У меня запущен Telegram-бот «JoyOfThisDay» на Windows-сервере. 
Он работает в режиме Webhook через связку: Telegram -> Cloudflare Worker -> Cloudflare Tunnel (cloudflared) -> Локальный порт 8080.  
Проблема: Server был перезагружен, и бесплатная ссылка Quick Tunnel изменилась. 
Бот перестал получать сообщения.Что нужно сделать:
Мне нужно вытащить новую случайную ссылку *.trycloudflare.com из логов службы туннеля на сервере и обновить её в коде моего Cloudflare Worker (broad-flower-22fb).
Напомни мне команду PowerShell, чтобы посмотреть актуальную ссылку в логах tunnel.log, и покажи код для Cloudflare Worker, куда эту ссылку нужно вставить.