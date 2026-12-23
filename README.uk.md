[English](README.md) | [Українська](README.uk.md) | [Español](README.es.md) | [Français](README.fr.md)

# sunshine-portage

Команди в стилі pacman для Gentoo Portage — для сонць Priorus і Midra системи SunshineOS (GPL-3.0-or-later).

    sunshine-portage -Syu                  # синхронізувати дерево, оновити те, що встановив Portage (@selected)
    sunshine-portage -S --needed firefox   # emerge www-client/firefox (примітки пояснюють назву, прапорці USE)
    sunshine-portage -R tree               # emerge --depclean app-text/tree
    sunshine-portage -Ss term | -Si pkg | -Q | -Qi | -Ql | -Qo FILE | -Qe | -Qu
    sunshine-portage --dry-run -S vim      # лише вивести команди
    sunshine-portage setup --sync          # налаштувати Portage і отримати підписане дерево (rsync або підписаний знімок)
    sunshine-portage map | check           # мапа володіння / нічого не належить двом власникам

Примітки йдуть у stderr як рядки `note:`; у конвеєрі вивід простий. Бібліотека: `from sunshine_portage import translate, Env, run_plan`
(`translate(argv)` повертає `Plan` з `.commands`, `.notes`, `.error`, `.output`, `.status`; нічого не виконується до `run_plan`).
`setup` завершується з кодом 0 лише коли все завершено, 3 — коли дерева Gentoo ще немає, 1 — коли відмовляє або зазнає невдачі. Йому потрібен Portage, зібраний із
порожнім `EPREFIX`, `gemato` і ключ релізів Gentoo; Arch та AUR поки що не постачають жодного з трьох. `--binhost` також потребує `getuto`.
Використовуйте `setup --sync --webrsync`, щоб отримати підписаний знімок Gentoo, коли rsync заблоковано. Дзеркало webrsync Gentoo може віддавати
знімок по HTTP; Portage перевіряє його підпис OpenPGP за допомогою пакетованого ключа релізів Gentoo, перш ніж йому довіряти.

## Безпека на основі Arch

Налаштування вимагає чинної функції Portage `userpriv` і створює окремий обліковий запис `portage` без прав root. Фази збирання ebuild виконуються від імені цього
облікового запису; злиття пакетів від root залишаються захищеними згенерованою мапою володіння pacman і перевіркою колізій перед встановленням. Цю межу
перевірено справжнім ebuild, який намагається писати в `/etc`. Це не повноцінна пісочниця Gentoo: не вважайте її ізоляцією процесів чи файлової системи
від усіх ресурсів хоста.

Дизайн: `docs/DESIGN.md`. Тести: `python3 -m unittest discover -s tests`; контейнери: `tests/container-gentoo.sh`, `tests/container-arch.sh`.
