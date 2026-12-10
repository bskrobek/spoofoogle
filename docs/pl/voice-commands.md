# Własne komendy lokalne

Otwórz **Mowa i pokoje → Komendy → Komendy lokalne**. Wybierz **Wszystkie głośniki**, aby zmienić wspólne wartości, albo konkretny głośnik dla jego nadpisania. Zapis działa od następnej wypowiedzi. Dopisywanie fraz nie wymaga trenowania Whispera ani zmiany słowa wybudzającego.

## Który język jest aktywny?

Profil wynika z **zapisanego języka rozpoznawania Whispera**, niezależnie od języka panelu i odpowiedzi Pipera:

| Ustawienie Whispera | Wbudowany zestaw komend |
| --- | --- |
| `pl` | Polski |
| `en` | Angielski |
| `auto`, niemiecki, francuski lub inny język rozpoznawania | Angielski wariant zapasowy |

`auto` ma własny profil; nie przełącza zestawu według języka wykrytego w każdej wypowiedzi. Dopisz do niego frazy, które mają działać. Zmiana języka rozpoznawania wybiera osobny zapisany zestaw; nie tłumaczy ani nie usuwa wcześniejszych własnych fraz. Najpierw zapisz zmianę Whispera, potem edytuj nowy profil.

Język odpowiedzi Pipera pozostaje niezależny. Odpowiedzi timerów korzystają z wybranego języka odpowiedzi tam, gdzie jest obsługiwany; synchronizacja odpowiada po polsku przy polskim języku odpowiedzi, w pozostałych przypadkach po angielsku.

## Edycja fraz wpisanych w polach

Każde pole zawiera bieżące domyślne frazy i zapisane własne dodatki. Rozpoznawanie PL zaczyna od polskich fraz; EN, auto i inne ustawienia od angielskich. Zmień, usuń lub dopisz linie, a potem kliknij **Zapisz komendy lokalne**. Nie ma przełączników trybu.

Dopisanie linii rozszerza zestaw. Usunięcie domyślnej linii zapisuje zmieniony zestaw dla tej czynności, więc usunięta fraza nie wróci po cichu. Pozostałe czynności i profile języków zachowują ustawienia.

Wpisuj jedną frazę w linii. Dopasowanie obejmuje **całą wypowiedź**, po ujednoliceniu wielkości liter, akcentów i interpunkcji. To zwykły tekst z obsługiwanymi polami opisanymi poniżej, nie wyrażenia regularne ani instrukcje dla AI. Sprzeczne znaczenia skonfigurowanych fraz są odrzucane. Znaki innych alfabetów są zachowywane.

| Czynność | Własny przykład | Działanie |
| --- | --- | --- |
| Ustawienie timera | `odliczaj herbatę przez {duration}` | Wymaga poprawnego czasu z liczbą/jednostką |
| Nazwany timer | `odliczaj {duration} o nazwie {name}` | Dodatkowo odczytuje nazwę |
| Anulowanie timera | `usuń odliczanie {name}` | Wybiera wskazany aktywny timer tego głośnika |
| Anulowanie wszystkich | `usuń wszystkie odliczania` | Osobna, wyraźna czynność |
| Lista / pozostały czas | `moje odliczania` | Odczyt stanu |
| Wyciszenie dzwonienia | `cisza na odliczaniu` | Tylko timery tego głośnika, których czas upłynął |
| Krótka komenda zatrzymania | `cicho teraz` | Nie anuluje oczekujących timerów innego głośnika |
| Zakończenie rozmowy | `żegnaj asystencie` | Kończy nasłuch rozmowy, a nie pozostałe timery |
| Synchronizacja HA | `aktualizuj mój dom` | Odświeża wspólny katalog metadanych; wymaga skonfigurowanego HA |
| Status synchronizacji | `jak tam katalog` | Sprawdza wynik bez uruchamiania kolejnego zadania |

Tworzenie timera wymaga `{duration}`; `{name}` jest opcjonalne. W anulowaniu można użyć `{name}`. Nie dodawaj pól do fraz synchronizacji, listy, wyciszenia i kończenia rozmowy. Przed polem szablonu muszą wystąpić stałe słowa. Domyślna gramatyka timerów obsługuje też warianty czasowników i nazw; panel pokazuje przykłady, nie pełną gramatykę.

Przykład niemiecki: przy Whisperze `de` dopisz `wecker {duration}` w ustawianiu timera. W polu Minuty dopisz `minuten` do początkowych angielskich jednostek; wtedy zadziała `wecker 2 minuten`. Możesz też dopisać `zwei = 2` w liczebnikach. Pozostałe frazy pozostają angielskie do ich edycji.

## Inne jednostki i liczebniki

Rozwiń **Jednostki czasu i liczebniki**. Te pola też są wypełnione z tego samego zestawu PL/EN. Zmień lub dopisz po jednym słowie w linii w polach Sekundy, Minuty lub Godziny. Liczebniki mają format `słowo = liczba`, np. `para = 2`. Dopisanie rozszerza zestaw, a usunięcie wpisów zapisuje zmienioną listę jako aktywną. Cyfry zawsze działają niezależnie od listy liczebników. Czas musi mieścić się od jednej sekundy do 24 godzin; błędna wartość nie jest zgadywana.

Alias jednostki musi być jednym słowem. Alias liczebnika to pojedyncze słowo z liczbą całkowitą od 1 do 86400. Nie można po cichu przypisać istniejącemu liczebnikowi lub jednostce innego czasu. Na czynność przypada maksymalnie 40 własnych fraz, po najwyżej 160 znaków; profile mają też wspólny limit objętości tekstu.

## Dotychczasowe ustawienia i reset

Wcześniejsze własne komendy kończące rozmowę pojawiają się w edytorze i pozostają aktywne. Możesz je zmieniać bez wyłączania komend timerów czy synchronizacji. **Przywróć domyślne** wypełnia pola fraz, jednostek i liczebników bieżącego języka jako szkic; dopiero **Zapisz komendy lokalne** stosuje zmianę. Pozostałe języki i głośniki zachowują swoje ustawienia. Nadal działają zwykłe opcje dziedziczenia ustawień głośnika.

Muzyka ma już własne edytowalne **aliasy muzyczne** i wybór języka w sekcji powyżej. Automatyczny język komend muzycznych korzysta teraz z tego samego wyboru PL/EN według Whispera; ręcznie wybrany język pozostaje zachowany. Dostępność muzyki nadal zależy od HA i powiązania urządzenia. Te listy nie zmieniają mechanizmu intencji w HA ani technicznych prób diagnostycznych.

## Test dzwonka natywnego timera

Wybierz głośnik w Timerach i użyj pokazanego pięciosekundowego testu głosowego. Frazy i jednostka sekund pochodzą z tego samego profilu komend, także po własnych zmianach. Instrukcja oznacza język rozpoznawania: angielski panel z polskim Whisperem prawidłowo pokazuje polskie komendy. Jeśli usunięto frazy ustawiania lub jednostki sekund, przywróć/dodaj je przed testem. Natywny protokół wymaga rozmowy głosowej; nie ma samej akcji dzwonka/wyłączenia z panelu. Zatrzymuj dzwonek przy właścicielu jego skonfigurowaną frazą. [Ograniczenia timerów](configuration.md#timery-natywne).
