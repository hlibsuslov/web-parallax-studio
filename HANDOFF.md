# HANDOFF — web-parallax-studio

Журнал передачи работы между агентами. Новые записи добавляются сверху.

---

## 2026-12-10 — форк и первая версия скилла

**Что сделано**
- Склонирован `maobao-ai/banana3-25d-parallax` (remote `upstream`), переработан в скилл `web-parallax-studio` (только английский).
- CLI `scripts/wps.py`: doctor, init, analyze, plan, run, collect, verify, stabilize, export, preview, video.
- Провайдеры: Gemini API (Interactions, urllib), Vertex, Antigravity (внутри и через `agy -p`), Codex, ручная передача.
- Анализ дизайна проекта (CSS/Tailwind v3-v4/shadcn, oklch/hsl → hex, шрифты, референсы), экспорт AVIF/WebP/SVG, INTEGRATION.md.
- Рантайм `<parallax-scene>`: layers / depth (WebGL steep parallax) / frames, pointer/tilt/scroll, tilt3d+popout, idle 5 с, SSR-постер, React-обёртка.
- 22 теста (unittest), проверка в браузере на синтетической сцене.

**Что дальше**
- Прогнать настоящую генерацию с `GEMINI_API_KEY` (сцена, элементы, глубина), поправить промпты по результату.
- Проверить маршрут `agy` на машине с Antigravity.
- Решить, публиковать ли репозиторий на GitHub (приватный или публичный).

**Открытые вопросы**
- Формат ответа модели на запрос карты глубины (в документации упоминается цветная шкала); пока по умолчанию используется глубина из слоёв, если модельная карта неудачна.

**Кто и когда**
- Claude Code, 2026-12-10 17:10.
