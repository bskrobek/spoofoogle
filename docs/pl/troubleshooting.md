# Rozwiązywanie problemów

| Objaw | Co sprawdzić |
| --- | --- |
| Nie wykrywa głośników | Wspólna sieć L2, mDNS/UDP 5353, izolacja klientów/gości, interfejs i wykrywanie Cast w HA. Nie wybieraj urządzenia wyłącznie po nazwie. |
| Proces działa, ale głośnik nie jest gotowy | Otwórz konfigurację urządzenia i zadaj prawdziwe pytanie głosowe. Sam proces nie potwierdza działającego S3. |
| Google mówi o braku Internetu | Sprawdź przygotowanie/bootstrap konkretnego urządzenia i bieżący transport. W razie potrzeby powtórz etap przygotowania. Nie odblokowuj całego WAN jako obejścia. |
| S3 odrzuca CA | Firmware może odrzucać łańcuch zgodności. Sprawdź zegar, audyt plików i test urządzenia. Poprawne pliki nie zmieniają zaufania firmware. |
| Pomocnicze play/www Google API odrzuca TLS, ale głos działa | Sprawdź diagnostykę. To nie potwierdza awarii głównego toru głosowego. Nie wymieniaj z tego powodu działających certyfikatów S3. |
| Model się nie pobiera | Miejsce na dysku, DNS/HTTPS do Hugging Face i wybrany model/głos. Przed aktywacją modele są sprawdzane. Zatrzymaj pobieranie przed przeniesieniem niekompletnego modelu i ponów. |
| Brak modelu Whisper | Pobierz go w Mowie i pokojach przed zapisem wyboru. Czysta paczka celowo nie zawiera wag. |
| Zły język odpowiedzi | Wybierz język odpowiedzi i pasujący głos. Rozpoznawanie i panel mają osobne ustawienia. Sprawdź nadpisania głośnika, kontekst i komendy kończące. |
| HA nie wykonuje poleceń | Adres MCP, token i zgodny zestaw narzędzi. Nie powtarzaj automatycznie czynności po timeout — mogła już zostać wykonana. |
| Odpowiadają dwa głośniki lub zły pokój | Testuj pojedyncze wypowiedzi i porównaj oczyszczone znaczniki czasu arbitrażu oraz tożsamości. Wpływ mają wzmocnienie i akustyka. Stały priorytet pokoju nie rozwiązuje tego ogólnie. |
| Wyłączenie timera niepotwierdzone | Mów przy głośniku z timerem. Wyłączenie wymaga jego aktywnej sesji głosowej. Zdalna obsługa innego głośnika nie jest dostępna. |

Przydatne polecenia:

```bash
systemctl status mini-panel mini-device-manager
journalctl -u mini-device-manager -n 100 --no-pager
.venv/bin/python -m pip check
```

Logi mogą zawierać adresy lokalne i tożsamości urządzeń. Oczyść je przed udostępnieniem. Nie dołączaj publicznie runtime/, sekretów, bootstrap/OAuth, nagrań ani zrzutów ruchu. Podaj system/Python, Gen1/Gen2, znaną wersję firmware, kroki i informację, czy faktycznie padła odpowiedź. Testy automatyczne nie potwierdzają zgodności nieprzetestowanego sprzętu/firmware.
