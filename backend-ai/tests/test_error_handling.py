import unittest


def summarize_text(text: str, ai_caller) -> str:
    """Simule la gestion d'erreur côté serveur avant l'intégration finale."""
    if not text or not text.strip():
        raise ValueError("Le texte à résumer est vide")

    try:
        result = ai_caller(text)
    except TimeoutError as exc:
        raise RuntimeError("Le service IA a mis trop de temps à répondre") from exc
    except Exception as exc:
        raise RuntimeError("Erreur interne du service IA") from exc

    if not result or not str(result).strip():
        raise RuntimeError("Le service IA a renvoyé une réponse vide")

    return str(result)


class TestErrorHandling(unittest.TestCase):
    def test_empty_text_raises_value_error(self):
        def fake_ai_caller(text: str) -> str:
            return "Résumé"

        with self.assertRaises(ValueError):
            summarize_text("   ", fake_ai_caller)

    def test_ai_timeout_raises_runtime_error(self):
        def fake_ai_caller(text: str) -> str:
            raise TimeoutError("Connection timed out")

        with self.assertRaises(RuntimeError):
            summarize_text("Cours sur les bases de données", fake_ai_caller)

    def test_ai_empty_response_raises_runtime_error(self):
        def fake_ai_caller(text: str) -> str:
            return ""

        with self.assertRaises(RuntimeError):
            summarize_text("Cours sur les réseaux", fake_ai_caller)


if __name__ == "__main__":
    unittest.main()