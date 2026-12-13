"""Construit le PDF d'un livrable (documentation technique ou manuel d'intégration) : page de garde avec photo, sommaire,
un saut de page par grande section, en-tête et pied de page.

Prérequis (une fois) :  sudo apt install python3-markdown weasyprint
Usage, depuis livrables/ :
    python3 pdf/construire_pdf.py "Documentation technique P-IA.md" PIA_Equipe3_Documentation.pdf
    python3 pdf/construire_pdf.py "Manuel d'intégration P-IA.md" PIA_Equipe3_ManuelIntegration.pdf
"""
import html
import re
import sys
from pathlib import Path

import markdown
from weasyprint import HTML

racine = Path(__file__).resolve().parent
source, sortie = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
texte = source.read_text(encoding="utf-8")

# Page de garde : on lit le tableau « Champ | Contenu » puis on le retire du corps
debut = texte.index("## Page de garde")
fin = re.search(r"^## 1\. ", texte, flags=re.M).start()
champs = dict(re.findall(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|$", texte[debut:fin], flags=re.M))
corps = texte[fin:]


def nettoyer(valeur):
    valeur = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", valeur)           # [texte](lien) -> texte
    return html.escape(valeur.replace("\\_", "_").replace("Equipe", "Équipe"))


titre = champs.get("Titre", "Documentation technique")
nature, _, sujet = titre.partition(" - ")
lignes = [("Membres", "Membres"), ("Équipe P-Robo partenaire", "Équipe P-Robo partenaire"),
          ("Dépôt Git", "Dépôt Git"), ("Dates", "Date")]
liste = "".join(f"<dt>{nom}</dt><dd>{nettoyer(champs[cle])}</dd>" for cle, nom in lignes if cle in champs)
# Photo propre au manuel ; la documentation technique garde couverture.jpg
photo = racine / ("couverture_manuel.jpg" if nature.startswith("Manuel") else "couverture.jpg")
couverture = f"""
<section class="couverture">
  <div class="bandeau">
    <div class="projet">Projet intégré Robotique &amp; IA - HELMo</div>
    <h1>{html.escape(nature)}</h1>
    <div class="sous-titre">{html.escape(sujet)}</div>
  </div>
  <div class="photo"><img src="{photo.as_uri()}"></div>
  <dl>{liste}</dl>
</section>"""

md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists", "toc"])
corps_html = md.convert(corps)

# Légendes : « <img> puis *Figure N …* » deviennent une figure indivisible
corps_html = re.sub(r"<p>(<img[^>]*>)</p>\s*<p><em>(Figure .*?)</em></p>",
                    r"<figure>\1<figcaption>\2</figcaption></figure>", corps_html, flags=re.S)

# Cases à cocher « - [ ] » des listes de contrôle
corps_html = re.sub(r"<li>\[ \] ", "<li class='case'>", corps_html)

# WeasyPrint ignore <ol start> : la numérotation reprend grâce au compteur CSS
corps_html = re.sub(r'<ol start="(\d+)">', lambda m: f'<ol style="counter-reset: list-item {int(m[1]) - 1}">', corps_html)

entrees = []
for jeton in md.toc_tokens:
    entrees.append((1, jeton))
    entrees += [(2, enfant) for enfant in jeton["children"]]
sommaire = "<section class='sommaire'><h2>Sommaire</h2><ul>" + "".join(
    f"<li class='n{n}'><a href='#{j['id']}'>{html.escape(j['name'])}</a></li>" for n, j in entrees
) + "</ul></section>"

page = f"<html lang='fr'><head><meta charset='utf-8'><title>{html.escape(titre)}</title></head><body class='{nature.split()[0].lower()}'>" \
       f"{couverture}{sommaire}{corps_html}</body></html>"
HTML(string=page, base_url=str(source.parent) + "/").write_pdf(sortie, stylesheets=[str(racine / "style.css")])
print("PDF écrit :", sortie)
