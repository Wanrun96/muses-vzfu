# SPDX-License-Identifier: GPL-3.0-only
"""Explicit omissions without VÚPOP. Full mode still needs 39 sheets."""
import os

from run_checks import CATALOG

SKIPPED = {
    "B_UM_4a_BPEJ_HPJ": "BPEJ a HPJ",
    "B_UM_4b_vodna_erozia": "vodná erózia podľa BPEJ",
    "B_UM_4c_veterna_erozia": "veterná erózia VÚPOP",
    "VZFU/A_UM_2_BPEJ_HPJ": "BPEJ a HPJ",
    "VZFU/A_UM_5a_typologicko_produkcne_kategorie": "kategórie TPK podľa BPEJ",
    "VZFU/A_UM_5b_ochrana_pody_pred_zaberom": "ochrana pôdy podľa BPEJ",
    "VZFU/A_UM_8a_vodna_erozia": "vodná erózia podľa BPEJ",
    "VZFU/A_UM_8b_veterna_erozia": "veterná erózia VÚPOP",
    "VZFU/C_UM_2a_vodna_eroz_a_protierozne_opatrenia": "opatrenia podľa BPEJ",
    "VZFU/VZFU_vysledna_mapa_1_funkcne_usporiadanie": "funkcie honov bez posúdenia pôdy neurčené",
}
SUPPORTED = tuple(name for name in CATALOG if name not in SKIPPED)
REUSED = ("B_UM_1_sirsie_vztahy", "VZFU/A_UM_1_sirsie_vztahy",
          "VZFU/A_UM_3a_digitalny_model_reliefu", "VZFU/A_UM_3b_expozicia_reliefu")
NEW = tuple(name for name in SUPPORTED if name not in REUSED)
MUSES_KEYS = ("2", "3a", "3b", "5", "6", "7", "vm1", "vm2", "vm3")
VZFU_KEYS = ("A3c", "A3d", "A4", "A6a", "A6b", "A7", "A9", "A10", "A11",
             "AG", "C1", "C1a", "C3a", "C4", "C4a", "C5a")

# Only the terrain campaign has four previously verified independent maps.
FRESH_MUSES_KEYS = ("1", *MUSES_KEYS)
FRESH_VZFU_KEYS = ("A1", "A3a", "A3b", *VZFU_KEYS)


def automatic_partial(without_vupop: bool) -> bool:
    return (without_vupop and os.environ.get("KP_AUTO_WITHOUT_VUPOP") == "1"
            and os.environ.get("KP_TERRAIN_MODE") != "without-vupop")
