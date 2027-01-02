"""Fast AI categorization service using llama.cpp API with caching."""

import json
import urllib.request
import urllib.error
import hashlib
import re
from typing import Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from services.logs.logger_service import setup_logger

logger = setup_logger("fast_ai_categorizer")


# Predefined patterns for common transactions - fast rule-based matching
PREDEFINED_PATTERNS = {
    "expense": [
        (r"mercadona|supermercado|carrefour|lidl|alcampo|dia|consum|ego|corte ingles", "Supermercado"),
        (r"farmacia|drogueria|parafarmacia", "Farmacia"),
        (r"gasolina|repsol|bp|shell|galp|petroalgarve", "Coche"),
        (r"parking|parking|aparcamiento|aparcamiento", "Parking"),
        (r"restaurante|bar|cafeter|snack|mcdonald|burger|pizza|hamburgues", "Restaurantes"),
        (r"gas|energia|electricidad|endesa|iberdrola|repsol", "Energía"),
        (r"agua|aigues|ayuntamiento", "Agua"),
        (r"telefono|movil|vodafone|orange|entel|telefon|movistar", "Teléfono"),
        (r"internet|wifi|jazztel|movistar|orange|entel|telefon", "Internet"),
        (r"gimnasio|deporte|fitness|padel|tenis|club|sport", "Deporte"),
        (r"peluqueria|peluquero|corte|peinado|belleza|estetica|estetic", "Peluquería"),
        (r"ropa|tienda|zara|mercado|compra|compras", "Ropa"),
        (r"ocio|cine|teatro|musica|concierto|festival", "Ocio"),
        (r"viaje|hotel|avenida|viajes|travel", "Viajes"),
        (r"suscripcion|spotify|netflix|disney|prime|apple|subscription", "Suscripciones"),
        (r"educacion|curso|clase|academia|escuela|colegio|universidad", "Educación"),
        (r"salud|clinica|hospital|dentista|medico|psicologo|fisioterap", "Salud"),
        (r"impuesto|hacienda| tributo|tax|irenta", "Impuestos"),
        (r"seguro|seguros|seguridad|aseguradora", "Seguros"),
        (r"hogar| furniture|muebles|deco|decoracion|jardin|brico", "Hogar"),
    ],
    "income": [
        (r"salario|nomina|sueldo|pago|salario migu|salario silvia|salary|wage", "Salario Miguel"),
        (r"bonus|bono|comisión|extra|bonus", "Bonus"),
        (r"dividendos?|dividends?", "Dividendos (inversión)"),
        (r"rendimientos?|interes(?:es)?|interest(?:s)?", "Intereses (cuenta)"),
        (r"venta de activ|venta de acti|venta activ|vta activ", "Venta de activos"),
        (r"reembolso|reembolso|reimburs", "Reembolsos"),
        (r"coche|coche", "Coche"),
        (r"belleza|belleza", "Belleza"),
        (r"ocio|ocio", "Ocio"),
    ],
}


class FastCategorizationService:
    """
    Optimized AI service for transaction categorization.
    
    Features:
    - Request caching to avoid re-calling AI for same descriptions
    - Batch processing for multiple transactions
    - Fallback to rules when AI unavailable
    - Lightweight prompts for speed
    """

    def __init__(self, db: Session, ai_host: str = "http://ai:8180", cache_size: int = 1000):
        """
        Initialize fast categorization service.
        
        Args:
            db: SQLAlchemy session
            ai_host: Host URL for llama.cpp API
            cache_size: Number of cached predictions
        """
        self.db = db
        self.ai_host = ai_host
        self.cache = {}  # Simple dict cache for speed
        self.cache_size = cache_size

    def _get_categories(self, type_: str) -> list:
        """Get categories for transaction type."""
        if type_ == "expense":
            from models import ExpensesCategory
            stmt = select(ExpensesCategory).where(ExpensesCategory.deleted_at.is_(None))
        elif type_ == "income":
            from models import IncomesCategory
            stmt = select(IncomesCategory).where(IncomesCategory.deleted_at.is_(None))
        elif type_ == "investment":
            from models import InvestmentsCategory
            stmt = select(InvestmentsCategory).where(InvestmentsCategory.deleted_at.is_(None))
        else:
            return []

        return list(self.db.execute(stmt).scalars().all())

    def _hash_description(self, description: str) -> str:
        """Create hash for caching."""
        return hashlib.md5(description.lower().encode()).hexdigest()

    def categorize(self, description: str, transaction_type: str) -> Optional[int]:
        """
        Categorize a single transaction using cached AI or rules.
        
        Returns category_id or None if no match.
        """
        if not description or not transaction_type:
            return None

        # Check cache first
        cache_key = self._hash_description(description)
        if cache_key in self.cache:
            return self.cache[cache_key].get("category_id")

        # Try predefined patterns first (fast rule-based matching)
        pattern_match = self._match_predefined_patterns(description, transaction_type)
        if pattern_match:
            return pattern_match

        # Get categories
        categories = self._get_categories(transaction_type)
        if not categories:
            return None

        # Build category list for prompt
        category_names = [c.name for c in categories]
        category_ids = {c.name: c.id for c in categories}

        # Improved prompt - clear format with examples
        categories_str = "\n".join(f"  - {c.name}" for c in categories)
        prompt = f"""Clasifica esta transacción financiera en una categoría.

Transacción: "{description}"

Categorías disponibles:
{categories_str}

Instrucciones:
- Elige la categoría que mejor encaja
- Si ninguna encaja bien, elige la más cercana
- Devuelve SOLO el nombre EXACTO de la categoría (sin comillas, sin explicación)

Respuesta:"""

        category_id = self._call_ai_fast(prompt, category_ids)

        # Cache result
        if len(self.cache) >= self.cache_size:
            # Remove oldest entry
            self.cache.pop(next(iter(self.cache)))
        self.cache[cache_key] = {"category_id": category_id}

        return category_id

    def _match_predefined_patterns(self, description: str, transaction_type: str) -> Optional[int]:
        """
        Fast rule-based matching using predefined regex patterns.
        Returns category_id if match found, None otherwise.
        """
        if not description:
            return None

        normalized_desc = self._normalize_text(description)
        
        patterns = PREDEFINED_PATTERNS.get(transaction_type, [])
        
        for pattern, category_name in patterns:
            if re.search(pattern, normalized_desc):
                # Find category ID by name
                categories = self._get_categories(transaction_type)
                for cat in categories:
                    if self._normalize_text(cat.name) == self._normalize_text(category_name):
                        logger.debug(f"Pattern match: '{description}' -> {category_name}")
                        return cat.id
        
        return None

    def _call_ai_fast(self, prompt: str, category_ids: dict) -> Optional[int]:
        """Make fast API call to llama.cpp with minimal overhead."""
        try:
            payload = {
                "messages": [
                    {"role": "system", "content": "Eres un clasificador de transacciones financieras español. Tu trabajo es asignar cada transacción a la categoría más apropiada. Devuelve SOLO el nombre EXACTO de la categoría de la lista proporcionada. Si ninguna categoría encaja, devuelve 'Otros'."},
                    {"role": "user", "content": prompt}
                ],
                "temperature": 0.0,
                "max_tokens": 15,
                "top_p": 0.5,
                "frequency_penalty": 0.5
            }

            req = urllib.request.Request(
                f"{self.ai_host}/v1/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST"
            )

            with urllib.request.urlopen(req, timeout=20) as response:
                result = json.loads(response.read().decode("utf-8"))

            content = result.get("choices", [{}])[0].get("message", {}).get("content", "").strip()

            # Clean up response - remove quotes, trailing punctuation, extra text
            content = content.strip('"\'').strip('.,;:').split('\n')[0].strip()
            
            # Take only the first few words if the response is long
            words = content.split()
            if len(words) > 3:
                content = ' '.join(words[:3])

            logger.debug(f"AI response: '{content}'")

            # Look for exact match first (case-insensitive)
            normalized_content = self._normalize_text(content)
            for name, cid in category_ids.items():
                if self._normalize_text(name) == normalized_content:
                    return cid

            # Try contains match for partial matches
            for name, cid in category_ids.items():
                if normalized_content in self._normalize_text(name) or self._normalize_text(name) in normalized_content:
                    return cid

            return None

        except Exception as e:
            logger.warning("AI categorization failed: %s", e)
            return None

    def _normalize_text(self, text: str) -> str:
        """Normalize text for comparison."""
        import unicodedata
        normalized = unicodedata.normalize("NFKD", str(text))
        return "".join(c for c in normalized if not unicodedata.combining(c)).strip().lower()
