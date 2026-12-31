# MyIPTV — облачное обновление плейлиста (GitHub Actions)

Парсер личного IPTV-плейлиста. Работает в GitHub Actions по расписанию и коммитит
обновлённый `out/MyIPTV.m3u` обратно в репозиторий.

## Что где лежит

- `build_myiptv.py`, `myiptv/` — парсер (только стандартная библиотека Python 3.12).
- `config/` — настройки (`settings.json`), критерии (`criteria.csv`), `rejected.txt`,
  список плейлистов-источников (`own_playlists.csv`).
- `data/catalog.csv` — каталог каналов с мета-классами.
- `out/MyIPTV.m3u` — готовый плейлист (обновляется workflow), `out/last_run.md` — отчёт о последнем запуске.
- `state/last_run.json` — состояние последнего запуска (для защиты от пустого результата).
- `.github/workflows/update-playlist.yml` — расписание: понедельник 04:30 (Новосибирск), плюс ручной запуск.

## Ссылка на плейлист

После публикации в публичный репозиторий:

```
https://raw.githubusercontent.com/<ваш-логин>/<имя-репозитория>/main/out/MyIPTV.m3u
```

В IPTVnator: Playlist → Add playlist → URL, вставить ссылку.

## Ручной запуск

Вкладка **Actions** → **Update MyIPTV playlist** → **Run workflow**.
