# Prywatność i przepływ danych

Whisper lokalnie rozpoznaje dźwięk, a Piper lokalnie syntezuje odpowiedź. Wybrany backend AI otrzymuje rozpoznany tekst, kontekst rozmowy i skonfigurowane informacje domu/urządzenia potrzebne do obsługi. Żądania HA trafiają do wskazanego MCP. Chmurowe AI i wyszukiwanie podlegają zasadom dostawcy. Lokalna mowa nie oznacza działania całego systemu offline.

Przygotowanie może wymagać wyraźnie uruchomionego, ograniczonego pobrania własnych danych bootstrap/OAuth głośnika. Lokalny cache dotyczy konkretnego urządzenia i jest potrzebny dla ścieżki zgodności. Nie trafia do paczki źródłowej i nie wolno go udostępniać. Instalator nie zawiera cudzego konta Google, ChatGPT, API ani HA.

Nagrania i zapisywanie transkrypcji diagnostycznych są domyślnie wyłączone. Opcjonalne przechwytywanie ma retencję; podczas przetwarzania może istnieć tymczasowy dźwięk. Metryki i stan timerów są lokalnie w runtime/, a logi mają ograniczenia. Przed włączeniem zapisu sprawdź Ustawienia i Diagnostykę.

Skrót hasła panelu jest w runtime/panel_auth.json. Sekrety API/MCP są zapisane lokalnie z ograniczonymi uprawnieniami i nie wracają w odpowiedziach panelu. Codex ma własny magazyn logowania. Język panelu i wybór głośnika to preferencje przeglądarki, nie dane logowania AI.

Kopia instalacji zawiera dane wrażliwe. Publiczne źródła eksportuj przez tools/build_source.py, sprawdź manifest i uruchom tools/audit_release.py. Sam .gitignore nie usuwa już zatwierdzonych danych ani nie oczyszcza archiwum. Ujawniony sekret trzeba unieważnić i usunąć z historii, nie tylko z bieżącego pliku.
