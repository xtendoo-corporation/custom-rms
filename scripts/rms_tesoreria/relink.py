# Restaura (sin borrar nada) los enlaces de /opt/odoo/auto/addons según addons.yaml. Otro proceso del contenedor compartido los regenera a veces.
import os
from doodbalib import ADDONS_DIR, SRC_DIR, addons_config
n = 0
for addon, repo in addons_config():
    dst = os.path.join(ADDONS_DIR, addon)
    if os.path.lexists(dst): continue
    os.symlink(os.path.relpath(os.path.join(SRC_DIR, repo, addon), ADDONS_DIR), dst); n += 1
if n: print('relink: restaurados', n)
# Módulos instalados en la copia que el addons.yaml local no enlaza (en prod sí están): mis_builder*
for addon, repo in (('mis_builder', 'mis-builder'), ('mis_builder_budget', 'mis-builder')):
    dst = os.path.join(ADDONS_DIR, addon)
    if not os.path.lexists(dst) and os.path.isdir(os.path.join(SRC_DIR, repo, addon)):
        os.symlink(os.path.relpath(os.path.join(SRC_DIR, repo, addon), ADDONS_DIR), dst); print('relink: enlazado', addon)
