[English](README.md) | [Українська](README.uk.md) | [Español](README.es.md) | [Français](README.fr.md)

# sunshine-portage

Comandos al estilo pacman para Gentoo Portage, para los soles Priorus y Midra de SunshineOS (GPL-3.0-or-later).

    sunshine-portage -Syu                  # sincroniza el árbol, actualiza lo que instaló Portage (@selected)
    sunshine-portage -S --needed firefox   # emerge www-client/firefox (las notas explican el nombre y los indicadores USE)
    sunshine-portage -R tree               # emerge --depclean app-text/tree
    sunshine-portage -Ss term | -Si pkg | -Q | -Qi | -Ql | -Qo FILE | -Qe | -Qu
    sunshine-portage --dry-run -S vim      # solo imprime los comandos
    sunshine-portage setup --sync          # configura Portage y obtiene el árbol firmado (rsync o una instantánea firmada)
    sunshine-portage map | check           # mapa de propiedad / nada pertenece a dos dueños

Las notas van a stderr como líneas `note:`; la salida es simple cuando se canaliza. Biblioteca: `from sunshine_portage import translate, Env, run_plan`
(`translate(argv)` devuelve un `Plan` con `.commands`, `.notes`, `.error`, `.output`, `.status`; no se ejecuta nada hasta `run_plan`).
`setup` termina con 0 solo cuando está completo, 3 cuando aún no hay árbol de Gentoo y 1 cuando se niega o falla. Necesita un Portage compilado con un
`EPREFIX` vacío, `gemato` y la clave de publicación de Gentoo; Arch y el AUR todavía no ofrecen ninguno de los tres. `--binhost` también necesita `getuto`.
Usa `setup --sync --webrsync` para obtener la instantánea firmada de Gentoo cuando rsync está bloqueado. El espejo webrsync de Gentoo puede servir
la instantánea por HTTP; Portage verifica su firma OpenPGP con la clave de publicación de Gentoo empaquetada antes de confiar en ella.

## Seguridad sobre una base Arch

La configuración exige la función `userpriv` efectiva de Portage y crea una cuenta `portage` dedicada sin privilegios de root. Las fases de compilación de ebuild se ejecutan con esa
cuenta; las fusiones de paquetes como root siguen protegidas por el mapa de propiedad de pacman generado y una comprobación de colisiones previa a la instalación. Este límite está
probado con un ebuild real que intenta escribir bajo `/etc`. No es un sandbox completo de Gentoo: no lo trates como aislamiento de procesos o del sistema de archivos
frente a todos los recursos del anfitrión.

Diseño: `docs/DESIGN.md`. Pruebas: `python3 -m unittest discover -s tests`; contenedores: `tests/container-gentoo.sh`, `tests/container-arch.sh`.
