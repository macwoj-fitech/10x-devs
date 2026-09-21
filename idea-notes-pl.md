# 10x money allotment

### Główny problem
Podczas zbierania oszczędności często następuje potrzeba ich podziału na cel, na który mają zostać wydane. Przykładowo część pieniędzy jest przeznaczona na zachcianki i bieżące potrzeby, część na inny cel, który chcemy osiągnąć za kilka lat, a część na emeryturę. Trzymanie wszystkich oszczędności na osobnych kontach w banku jest mało praktyczne - utrzymanie wielu kont często wiąże się ze spełnianiem warunków dla każdego z tych kont, aby jego prowadzenie było darmowe lub aby promocja była aktywna. Dużo wygodniej byłoby trzymać pieniądze na jednym koncie oszczędnościowym. Problem polega na tym, aby wiedzieć dokładnie ile pieniędzy jest odłożonych na konkretny cel, zwłaszcza biorąc pod uwagę comiesięczną kapitalizację odsetek.

### Najmniejszy zestaw funkcjonalności
- Prosta strona, na której można założyć konto do prowadzenia księgowania środków. Hostowana na mikr.us frog (https://frog.mikr.us/).
- Nowy użytkownik aby utworzyć konto musi jedynie podać unikatowy login i hasło
- Użytkownicy logują się loginem i hasłem
- Administrator (nieusuwalne konto) może usuwać innych użytkowników, ale nie może robić nic innego z innymi kontami.
- Przewidywana liczba użytkowników to max. kilkanaście, kilkadziesiąt
- Użytkownik ma mieć możliwość dodania max. kilku celi, na które chce oszczędzać. Po utworzeniu konta konieczność dodania przynajmniej jednego celu, później można dodawać kolejne cele. W momencie dodawania celu można zdefiniować, ile środków jest do niego przypisanych.
- Ekstremalnie prosty interfejs na stronie wyświetlający informację o saldzie każdego ze zdefiniowanych celów. W menu możliwość dodania lub usunięcia celu.
- Usunięcie celu kasuje wszystkie przypisane do niego środki, jeżeli te nie są już równe zero.
- Użytkownicy sami dodają wpłaty/wypłaty środków, deklarując przy tym, którego celu dotyczy wpłata/wypłata
- Specjalny rodzaj wpłaty to kapitalizacja odsetek. Użytkownicy sami wpisują ile pieniędzy dostali z tytułu kapitalizacji. Środki te dzielone są pomiędzy wszystkie cele proporcjonalnie do tego, jakie jest saldo każdego celu w momencie dodawania wpisu o otrzymanych odsetkach.
- Analogiczny mechanizm dotyczy ewentualnej opłaty za prowadzenie konta - saldo wszystkich celów pomniejszane jest proporcjonalnie do ich salda.
- Brak możliwości ustawienia ujemnego salda któregokolwiek z celów.

### Co nie wchodzi w zakres MVP
- Weryfikacja maila itp.
- Modyfikowanie wykonanych wpłat/wypłat.
- Generowanie wykresów podsumowań, raportów itp.