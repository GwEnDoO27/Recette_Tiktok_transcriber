import re
from typing import Any, Callable, Dict, List, Optional

from bs4 import BeautifulSoup
from pydantic import ValidationError
from recipe_scrapers import scrape_html

from internals.core.Downloading.safe_http import fetch_public
from internals.core.recipe import Ingredient, Recipe, RecipeError


def _optional(read: Callable[[], Any]) -> Optional[str]:
    """recipe-scrapers lève une exception pour chaque champ absent."""
    try:
        value = read()
    except Exception:
        return None
    return str(value) if value else None


def _minutes(read: Callable[[], Any]) -> Optional[str]:
    value = _optional(read)
    return f"{value} min" if value else None


def _is_step_class(name: Optional[str]) -> bool:
    name = (name or "").lower()
    return any(k in name for k in ("instruction", "preparation", "etape", "step")) and not any(
        k in name for k in ("time", "temps", "title", "titre", "number", "ingr")
    )


def _outermost(elements: list) -> list:
    """Écarte les éléments contenus dans un autre, pour ne pas lire deux fois."""
    ids = {id(element) for element in elements}
    return [e for e in elements if not any(id(parent) in ids for parent in e.parents)]


def _step_texts(element: Any) -> List[str]:
    """Découpe un bloc d'instructions en étapes."""
    for parts in (
        element.find_all("li"),
        element.find_all("div", class_=_is_step_class),
        element.find_all("p"),
    ):
        if parts:
            element_parts = _outermost(parts)
            break
    else:
        element_parts = [element]
    texts = [part.get_text(" ", strip=True) for part in element_parts]
    return [text for text in texts if text]


# Ce qui entoure l'article : menus, commentaires, pied de page...
_NOISE = ["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg"]
_NOISE_IDS = re.compile(r"comment|respond|sidebar|share|related|newsletter", re.IGNORECASE)


def page_text(html: str) -> str:
    """Texte principal d'une page, pour une recette écrite en texte libre."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup.find_all(_NOISE):
        tag.decompose()
    for tag in soup.find_all(id=_NOISE_IDS) + soup.find_all(class_=_NOISE_IDS):
        if not tag.decomposed:
            tag.decompose()
    main = soup.find("article") or soup.find("main") or soup.body or soup
    lines = (" ".join(line.split()) for line in main.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)


class RecipbyWebsite:
    @staticmethod
    def _fallback_parser(html: str, url: str) -> Dict:
        """
        Parser de secours utilisant BeautifulSoup pour extraire les recettes
        des sites non supportés par recipe-scrapers.
        """
        soup = BeautifulSoup(html, 'lxml')

        # Extraire le titre
        title = "Recette sans titre"

        # Stratégies de recherche du titre (par ordre de priorité)
        title_selectors = [
            ('h1', {'class': lambda x: x and 'recipe' in x.lower()}),
            ('h1', {'class': lambda x: x and 'title' in x.lower()}),
            ('h1', {}),
            ('meta', {'property': 'og:title'}),
            ('title', {})
        ]

        for tag, attrs in title_selectors:
            if tag == 'meta':
                element = soup.find(tag, attrs)
                if element and element.get('content'):
                    title = element['content']
                    break
            else:
                element = soup.find(tag, attrs)
                if element and element.get_text(' ', strip=True):
                    title = element.get_text(' ', strip=True)
                    break

        # Extraire les ingrédients
        ingredients = []

        # Stratégies de recherche des ingrédients
        ingredient_patterns = [
            # Journaldesfemmes.fr - structure spécifique
            ('ul', {'class': lambda x: x and 'app_recipe_list' in str(x)}),
            # Balises avec classes spécifiques aux ingrédients
            ('ul', {'class': lambda x: x and any(keyword in str(x).lower() for keyword in ['ingredient', 'ingr'])}),
            ('ol', {'class': lambda x: x and any(keyword in str(x).lower() for keyword in ['ingredient', 'ingr'])}),
            # Schema.org
            ('ul', {'itemprop': 'recipeIngredient'}),
        ]

        for tag, attrs in ingredient_patterns:
            element = soup.find(tag, attrs)
            if element:
                items = element.find_all('li', recursive=False)
                if items:
                    for item in items:
                        text = item.get_text(' ', strip=True)
                        # Nettoyer les espaces multiples
                        text = ' '.join(text.split())
                        if text and len(text) > 2:
                            ingredients.append(text)
                    if ingredients:
                        break

        # Extraire les instructions, de la structure la plus précise à la plus vague
        instructions: List[str] = []
        for selector in (
            {'name': 'li', 'class_': re.compile('bu_cuisine_recette_prepa')},  # journaldesfemmes.fr
            {'attrs': {'itemprop': 'recipeInstructions'}},
            {'name': ['div', 'ol', 'ul'], 'class_': _is_step_class},
        ):
            instructions = [
                # "1 Préparation..." -> "Préparation..."
                re.sub(r'^\d+\s*(?=[A-ZÀ-Ý])', '', text)
                for element in _outermost(soup.find_all(**selector))
                for text in _step_texts(element)
            ]
            if instructions:
                break

        # Mieux vaut un échec qu'une note où les ingrédients servent d'étapes.
        if set(instructions) & set(ingredients):
            instructions = []

        return {"title": title, "steps": instructions, "ingredients": ingredients}

    @staticmethod
    def _scrape(html: str, url: str) -> Dict:
        scraper = scrape_html(html, org_url=url, supported_only=False)
        return {
            "title": scraper.title(),
            "ingredients": scraper.ingredients(),
            "steps": scraper.instructions_list(),
            "category": _optional(scraper.category),
            "servings": _optional(scraper.yields),
            "prep_time": _minutes(scraper.prep_time),
            "cook_time": _minutes(scraper.cook_time),
        }

    @staticmethod
    def extract_from_website(url: str) -> Recipe:
        url, html = fetch_public(url)
        return RecipbyWebsite.parse_recipe(html, url)

    @staticmethod
    def parse_recipe(html: str, url: str) -> Recipe:
        """Recette structurée de la page ; RecipeError si la page n'en a pas."""
        # recipe-scrapers d'abord, puis le parser de secours
        for read in (RecipbyWebsite._scrape, RecipbyWebsite._fallback_parser):
            try:
                data = read(html, url)
                data["ingredients"] = [
                    Ingredient(name=text, quantity="") for text in data["ingredients"]
                ]
                return Recipe(**data)
            except ValidationError:
                print(f"{read.__name__}: recette incomplète pour {url}")
            except Exception as e:
                print(f"{read.__name__}: échec pour {url}: {e}")
        raise RecipeError("Aucune recette trouvée sur cette page.")
