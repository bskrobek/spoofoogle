# Rozwiązywanie problemów

Prawidłową kolejność opisuje [kreator pierwszej konfiguracji](first-run.md). **Szczegóły i diagnostyka** na karcie głośnika zawierają dane techniczne; wykonuj jedną bieżącą instrukcję wyświetlaną nad nimi.

| Objaw | Sprawdzenie lub dalsze działanie |
| --- | --- |
| Brak głośników w skanie | Ta sama podsieć L2, mDNS/UDP 5353, brak izolacji klientów, właściwy interfejs serwera oraz sparowanie i działające sterowanie w Google Home. Samo wykrywanie nie wymaga HA. |
| Parowanie w Google Home nie działa przy uruchomionym Spoofoogle | Wstrzymaj obsługę przyciskiem kreatora i poczekaj na zatrzymanie przechwytywania. Przed parowaniem sprawdź inne serwery Spoofoogle i ograniczenia Internetu na routerze. |
| Drugi głośnik nie przygotowuje się po skonfigurowaniu pierwszego | Pierwotny skan może mieć ponad pięć minut. Przygotowanie próbuje ponownie wykryć nieprzygotowane urządzenie; jeśli nadal się nie uda, ponów skan i wybierz aktualną tożsamość. Nie trzeba restartować całego kreatora. |
| Po restarcie nie dociera OAuth | Uruchom pobieranie przed restartem i zadaj krótkie pytanie podczas pięciominutowego odliczania. Sprawdź dostępność w Google Home, LAN i aktualne IP. **Dla Gen1**, gdy żądania nadal brak, spróbuj zmienić głośność tego głośnika w Google Home przy otwartym oknie i ponów pytanie. To opcjonalne obejście problemu z bootstrap/OAuth, a nie operacja na certyfikatach TLS. |
| Okno OAuth wygasło | Ponów przygotowanie/pobieranie dla tego głośnika. Późniejsze pytanie nie otwiera okna. Wystarczy restart zasilania; nie wykonuj resetu fabrycznego tylko z powodu tego błędu. |
| TLS jest gotowy, ale brakuje danych urządzenia | To osobne kontrole. Kreator automatycznie przygotowuje wspólny TLS; brakujące własne dane bootstrap/OAuth głośnika wymagają dozwolonego jednorazowego pobrania. |
| Głośnik odpowiedział, ale przygotowanie nadal czeka | Sprawdź, czy oczekuje na OAuth, czy na Twoje potwierdzenie słyszalnej odpowiedzi. Wysłanie głosu i pobranie OAuth to osobne etapy. Potwierdź wyłącznie odpowiedź rzeczywiście słyszalną i poprawną. |
| Po restarcie skonfigurowany głośnik czeka na połączenie głosowe | Zapisany test dotyczy wcześniejszego działania. Zadaj nowe pytanie i sprawdź aktualną gotowość transportu; sam działający proces nie potwierdza aktywnego połączenia głosowego. |
| Google mówi, że nie może połączyć się z Internetem | Sprawdź etap przygotowania/bootstrap oraz bieżące logi transportu. W razie potrzeby powtórz przygotowanie urządzenia. Działanie przez obejście internetowe nie jest dowodem działania lokalnego toru głosowego. |
| S3 odrzuca CA | Firmware może odrzucać łańcuch zgodności. Sprawdź zegar, audyt łańcucha i test tego urządzenia. Poprawne pliki nie zmieniają magazynu zaufania firmware. |
| Pomocnicze play/www Google API odrzuca TLS, a głos działa | Sprawdź diagnostykę; taki błąd nie dowodzi uszkodzenia głównego toru głosu. Nie zastępuj działających certyfikatów S3 tylko z tego powodu. |
| Brak pokoi HA / błąd sprawdzenia MCP | Do rozmów, timerów i lokalnych pokoi można pominąć HA. Dla HA zapisz pełny URL MCP wraz z tajną ścieżką, jeśli występuje, sprawdź wymagane narzędzia i odśwież pokoje. Adres panelu HA nie jest adresem MCP. |
| Nie można powiązać głośnika z HA | Dodaj Google Cast w HA i sprawdź UUID Cast, urządzenie i przypisany pokój. Przed zmianą trybu HA lub zapisem pokoju HA wyłącz obsługę tego głośnika. Nazwy lokalne nie służą do dopasowywania tożsamości. |
| Po resecie fabrycznym pozostał stary duplikat | Ponów skan i wybierz nowy UUID. Wyłącz i usuń nieaktywny stary profil w Spoofoogle. Usunięcie nie kasuje urządzenia w Google Home/HA, a OAuth nie jest kopiowane do nowej tożsamości. |
| Błąd pobierania lub brak modelu | Sprawdź miejsce na dysku i dostęp DNS/HTTPS do Hugging Face. Pobierz model w Mowa i pokoje przed zapisaniem wyboru. Zatrzymaj pobieranie przed przenoszeniem niepełnych plików. Czysta paczka źródeł nie zawiera wag. |
| Zły język odpowiedzi | Zapisz język odpowiedzi i pasujący głos Pipera; rozpoznawanie i panel mają osobne języki. Sprawdź nadpisania głośnika, własny kontekst i komendy kończące. |
| Polecenie HA przekracza czas | Sprawdź MCP oraz udostępnienie encji Assistowi dla lokalnego toru. Timeout nie dowodzi, że akcja nie została wykonana; przed ponowieniem sprawdź stan urządzenia. |
| Odpowiadają dwa głośniki / wygrywa dalszy | Testuj jedną wypowiedź naraz i porównuj oczyszczone czasy arbitrażu oraz tożsamości urządzeń. Wzmocnienie firmware i akustyka wpływają na wynik. Stały priorytet pokoju jedynie przenosi problem. |
| Wyłączenie timera jest niepotwierdzone | Mów przy głośniku będącym właścicielem timera. Natywne wyłączenie wymaga jego aktywnej sesji głosowej. Zdalne wyłączanie timera innego głośnika nie jest dostępne. |
| W panelu nie ma transkrypcji | Świeża instalacja zapisuje je na 6 godzin; aktualizacja zachowuje wcześniejsze wybory. Sprawdź zapis, termin i retencję w Ustawieniach. Późniejsze włączenie zapisu nie odzyska tekstu, który wygasł lub nie był zapisany. |
| Aktywność API pokazuje Brak środków API | Otwórz rozliczenia dostawcy. OpenAI `credit_balance_exhausted`/DeepSeek 402 różnią się od chwilowego limitu zapytań. Test listy/dostępu do modelu nie sprawdza środków. |
| Brak modelu Codexa w Odpowiedziach | Dostawcę i model wybiera się razem w Asystent AI → Połączenia. Odpowiedzi zawierają effort/styl. |
| Usuń klucz API jest nieaktywne | Nie ma klucza zapisanego w pliku dla dostawcy albo klucz pochodzi ze środowiska serwera. Usunięcie klucza nie zmienia backendu. |
| Brak dziennego limitu Codexa lub danych tokenów | Długości okien pochodzą z CLI, zwykle pięć godzin/tydzień. Dzienne tokeny są opcjonalne, a dane konta obejmują inne sesje. |
| Angielski panel pokazuje polski przykład timera | Sprawdź oznaczenie języka rozpoznawania. Polski Whisper korzysta z polskich fraz niezależnie od UI; własne komendy są danymi użytkownika. |
| Wersja firmware jest nieznana | Ponów skan z urządzeniem dostępnym w LAN. To opcjonalne metadane tylko do odczytu, a nie instalator firmware. |
| Długa strona sprawia wrażenie przeładowywania | Zwykłe odświeżanie zachowuje formularze, fokus, zaznaczenie i rozwinięte szczegóły. Jeśli je resetuje, podaj dokładną stronę/sekcję i kroki odtworzenia. |
| Wspólne ustawienia głosu są odrzucane | Sprawdź nadpisania głośników: głos Pipera musi pasować do języka odpowiedzi. Konflikt jest odrzucany przed zapisem; popraw nadpisanie lub zachowaj zgodny wspólny wybór. |
| Zapis ustawień został przerwany | Inicjalizacja odtwarza niedokończoną transakcję z prywatnej kopii. Zachowaj runtime/settings_transaction.json i settings_backups prywatnie; nie usuwaj danych odzyskiwania, żeby ominąć błąd. |
| Push na main nie pojawia się w Aktualizacjach | Aktualizator instaluje opublikowane, wersjonowane GitHub Releases, nie commity gałęzi. Wydanie wymaga sprawdzonego archiwum, metadanych i sum kontrolnych; zobacz instrukcję aktualizacji. |
| Nowe dane pozostały w kopii po błędzie wydania | Rollback przywraca poprzednią bieżącą konfigurację, a nowe/zastąpione obiekty zachowuje w rollback-new-data w kopii aktualizacji. quarantine.json wskazuje pierwotne ścieżki; przed ręcznym przywróceniem sprawdź zgodność. |

## Czas OAuth i głośność w Google Home

Gen1 może uruchomić się i nawet zestawić tor głosowy, zanim nadejdzie oczekiwane żądanie OAuth. W zaobserwowanej konfiguracji żądanie dotarło po zmianie głośności tego głośnika w Google Home, a pomocnik zapisał odpowiedź HTTP 200. Uzasadnia to opcjonalną wskazówkę dla Gen1, gdy po restarcie nie nadchodzi OAuth; nie czyni zmiany głośności obowiązkowym krokiem dla Gen1/Gen2. Chodzi o żądanie OAuth i odpowiedź konfiguracji urządzenia, a nie wystawianie lub generowanie certyfikatów TLS. Nie musi to pomagać na każdym firmware.

Korzystaj z aktualnego pięciominutowego okna, nie z licznika poprzedniej próby. Pobieranie kończy się wcześniej po zapisaniu wymaganych danych; potem dokończ test głosowy i potwierdzenie słyszalnej odpowiedzi. Jeśli mimo dostępności LAN pobieranie stale się nie udaje, w zgłoszeniu podaj oczyszczony etap przygotowania, generację i czasy. Nie publikuj odpowiedzi OAuth.

## Sprawdzanie usług i zgłoszenia

```bash
systemctl status mini-panel mini-device-manager
journalctl -u mini-device-manager -u mini-panel -n 100 --no-pager
.venv/bin/python -m pip check
```

Logi mogą zawierać lokalne adresy i tożsamości urządzeń. Przejrzyj i oczyść je przed udostępnieniem; nie dołączaj runtime/, danych logowania, bootstrap/OAuth, transkrypcji, nagrań ani przechwyconego ruchu do publicznych zgłoszeń. Podaj system/Python, Gen1/Gen2, firmware, jeśli znany, dokładne kroki i informację, czy głośnik naprawdę odpowiedział. Testy automatyczne nie potwierdzają zgodności niesprawdzonego firmware/urządzenia.

### Środki API i limity zapytań

**Brak środków API** oznacza jednoznaczną odpowiedź dostawcy o wyczerpanym saldzie (OpenAI `credit_balance_exhausted`, DeepSeek HTTP 402). **Limit wydatków** i **Środki / limit API** wskazują ograniczenia rozliczeń; **Limit zapytań** oznacza chwilowe ograniczenie liczby żądań. Sprawdź rozliczenia albo odczekaj zgodnie z komunikatem. Opisy są widoczne w aktywności, diagnostyce i stanie połączenia AI oraz w odpowiedzi głosowej. Ostatni błąd dostawcy znika po udanej odpowiedzi głosowego API albo zmianie klucza; test dostępu do modelu nie sprawdza środków. Starsze wpisy bez kodu pozostają ogólnym błędem API. Jeśli wysłano już akcję HA, pierwszeństwo ma ostrzeżenie o braku potwierdzenia — sprawdź stan urządzenia przed ponowieniem. Logi zachowują tylko dozwolone kategorie, status i kody, bez surowej treści odpowiedzi dostawcy.

### Test dzwonka timera

Gen1/Gen2 korzystają z natywnych timerów. Polecenia ustawienia i zatrzymania są wysyłane wewnątrz rozmowy głosowej, więc wybór głośnika nie udostępnia testu z panelu poza rozmową. Zakładka Timery pokazuje pięciosekundowy test głosowy z fraz i jednostki sekund skonfigurowanych dla tego głośnika. Obudź wybrany głośnik, wypowiedz pokazaną komendę, odczekaj do dzwonka i użyj pokazanej frazy zatrzymania. Dawny trzysekundowy test z panelu dotyczy starszego transportu lokalnego/Cast i nie jest oferowany dla głośników z timerami natywnymi.
