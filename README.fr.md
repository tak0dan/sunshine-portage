[English](README.md) | [Українська](README.uk.md) | [Español](README.es.md) | [Français](README.fr.md)

# sunshine-portage

Commandes de style pacman pour Gentoo Portage, pour les soleils Priorus et Midra de SunshineOS (GPL-3.0-or-later).

    sunshine-portage -Syu                  # synchronise l'arbre, met à jour ce que Portage a installé (@selected)
    sunshine-portage -S --needed firefox   # emerge www-client/firefox (les notes expliquent le nom, les drapeaux USE)
    sunshine-portage -R tree               # emerge --depclean app-text/tree
    sunshine-portage -Ss term | -Si pkg | -Q | -Qi | -Ql | -Qo FILE | -Qe | -Qu
    sunshine-portage --dry-run -S vim      # n'affiche que les commandes
    sunshine-portage setup --sync          # configure Portage et récupère l'arbre signé (rsync ou un instantané signé)
    sunshine-portage map | check           # carte de propriété / rien n'appartient à deux propriétaires

Les notes vont sur stderr sous forme de lignes `note:` ; la sortie est simple en cas de redirection. Bibliothèque : `from sunshine_portage import translate, Env, run_plan`
(`translate(argv)` renvoie un `Plan` avec `.commands`, `.notes`, `.error`, `.output`, `.status` ; rien ne s'exécute avant `run_plan`).
`setup` se termine avec 0 uniquement lorsqu'il est complet, 3 quand il n'y a pas encore d'arbre Gentoo, 1 quand il refuse ou échoue. Il nécessite un Portage compilé avec un
`EPREFIX` vide, `gemato` et la clé de publication de Gentoo ; Arch et l'AUR n'en fournissent encore aucun des trois. `--binhost` nécessite aussi `getuto`.
Utilisez `setup --sync --webrsync` pour récupérer l'instantané signé de Gentoo lorsque rsync est bloqué. Le miroir webrsync de Gentoo peut servir
l'instantané en HTTP ; Portage vérifie sa signature OpenPGP avec la clé de publication Gentoo empaquetée avant de lui faire confiance.

## Sécurité sur une base Arch

L'installation exige la fonctionnalité Portage `userpriv` effective et crée un compte `portage` dédié, sans privilèges root. Les phases de compilation des ebuilds s'exécutent sous ce
compte ; les fusions de paquets en root restent protégées par la carte de propriété pacman générée et une vérification de collisions avant installation. Cette frontière est
testée avec un vrai ebuild qui tente d'écrire sous `/etc`. Ce n'est pas un bac à sable Gentoo complet : ne le considérez pas comme une isolation des processus ou du système de fichiers
vis-à-vis de toutes les ressources de l'hôte.

Conception : `docs/DESIGN.md`. Tests : `python3 -m unittest discover -s tests` ; conteneurs : `tests/container-gentoo.sh`, `tests/container-arch.sh`.
