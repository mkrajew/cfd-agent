---
title: "Autonomiczne prowadzenie symulacji CFD przez agentów opartych na dużych modelach językowych"
subtitle: "Budowa systemu wieloagentowego cfd-agent i wyniki jego badań"
author: "Mateusz Krajewski"
date: "Grudzień 2026"
lang: pl
---

\floatplacement{figure}{H}

**Streszczenie.** Opracowano system wieloagentowy, który na podstawie opisu słownego wykonuje kompletną symulację CFD, od planu i geometrii po analizę wyników. Z modelem `gpt-oss-120b` zaliczył on 3 z 15 przebiegów serii głównej, a po zastosowaniu silniejszego modelu (`gpt-5.4`) 2 z 7 zadań. Claude Code z modelem `claude-opus-5-5`, pracujący bez tego systemu i w korzystniejszych warunkach, zaliczył 7 z 7. Automatyzacja prostych symulacji jest zatem możliwa, a ograniczeniem były możliwości modelu i organizacja jego pracy, a nie narzędzia.

# Cel i zakres pracy

Celem pracy było sprawdzenie, czy agenci oparci na dużych modelach językowych (LLM) potrafią samodzielnie przeprowadzić symulację przepływu na podstawie opisu zadania. Zastosowano siedem zadań laminarnych: wnękę z ruchomą ścianką (Re = 100 i 1000), przepływ w rurze, opływ walca (Re = 20 i 100), przepływ za uskokiem i opływ płaskiej płyty. Dwa ostatnie są zadaniami kontrolnymi, nieużywanymi podczas rozwijania systemu. Zadanie zaliczano, jeżeli wyniki mieściły się w tolerancjach względem danych referencyjnych, niedostępnych dla agentów.

# Serie badań M1–M4

Badania podzielono na cztery serie, oznaczone symbolami M1–M4 (Tabela \ref{tab:serie}):

- **M1** – pierwsza, uproszczona wersja systemu, sprawdzona na jednym zadaniu (wnęka, Re = 100);
- **M2** – rozbudowany system z tym samym modelem, sprawdzony na pięciu zadaniach;
- **M3** – ulepszony system z silniejszym modelem, sprawdzony na siedmiu zadaniach, w tym dwóch kontrolnych;
- **M4** – te same siedem zadań wykonane przez Claude Code, bez opracowanego systemu.

\Needspace{4.5cm}

| | M1 | M2 | M3 | M4 |
|:-----------------------------|:-----------------|:----------------|:----------------|:---------------------|
| Wykonawca | system bez weryfikacji i pętli | pełny system | pełny system, wersja 0.3.0 | Claude Code bez systemu |
| Model | `gpt-oss-120b` | `gpt-oss-120b` | `gpt-5.4` | `claude-opus-5-5` |
| Zadania × przebiegi | 1 × 5 | 5 × 3 | 7 × 1 | 7 × 1 |
| Limit czasu i kosztu przebiegu | 2 h; 1 USD | 2 h; 1 USD | 4 h; 10 USD | do 3 obliczeń po 1 h |
| Koszt modelu w serii | 0,54 USD | 1,93 USD | 16,92 USD | nie mierzono |
| **Zaliczone** | **2 z 5** | **3 z 15** | **2 z 7** | **7 z 7** |

Table: Konfiguracja i wyniki serii. Serie różnią się jednocześnie modelem, wersją systemu i limitami, dlatego nie stanowią porównania modeli. \label{tab:serie}

# Opracowany system

Pracą siedmiu agentów kieruje deterministyczny program nadrzędny (Rysunek \ref{fig:system}). Każdy agent odpowiada za jeden etap i przekazuje dalej wyłącznie pliki (Tabela \ref{tab:agenci}). Po nieudanej kontroli otrzymuje komunikat o błędzie i ma najwyżej trzy próby w jednym przejściu etapu. Nieudane obliczenia lub zastrzeżenia modułu weryfikacji uruchamiają pętlę korekcyjną, czyli powrót do wcześniejszego etapu (najwyżej dziesięć razy).

![Schemat blokowy opracowanego systemu wieloagentowego.\label{fig:system}](pl_system.pdf){width=100%}

Kod napisany przez model działa w kontenerach bez dostępu do sieci i danych uwierzytelniających. Agenci korzystają z przykładów OpenFOAM i siedmiu notatek technicznych o charakterze ogólnym.

\Needspace{4.5cm}

| Agent | Zadanie | Kontrola automatyczna po etapie |
|:--------------|:-------------------------------------------|:----------------------------------------------------------------|
| Planowanie | specyfikacja obliczeń | spójność wymiarów, szacowany czas obliczeń |
| Geometria | skrypt CadQuery, nazwy powierzchni | poprawna bryła, każda powierzchnia nazwana raz |
| Siatka | skrypt Gmsh, siatka OpenFOAM | `checkMesh`, jedna warstwa komórek, limit liczby komórek |
| Konfiguracja | pliki OpenFOAM | kompletność plików, krótkie obliczenie próbne |
| Obliczenia | uruchomienie solvera, diagnoza | osiągnięcie stanu ustalonego lub okresowego |
| Analiza | wielkości wynikowe i wykresy | komplet wielkości, omówienie zbieżności |
| Weryfikacja | ocena poprawności fizycznej | kompletność i niesprzeczność oceny |

Table: Podział zadań między agentów oraz kontrole automatyczne. \label{tab:agenci}

# Infrastruktura w chmurze Azure

System działa w chmurze Microsoft Azure. Zasoby (Tabela \ref{tab:azure}) zdefiniowano w plikach Bicep i wdrożono poleceniem `az deployment sub create`; model `gpt-5.4` dodano osobno. Z chmurą łączono się z komputera lokalnego za pomocą narzędzia Azure CLI, po zalogowaniu poleceniem `az login`. Maszynę uruchamiano poleceniem `az vm start`, a programy na niej przez `az vm run-command` lub połączenie SSH z kluczem.

Na maszynie wirtualnej działa program nadrzędny, który wysyła zapytania do modeli w usłudze Azure AI Foundry, uruchamia obliczenia w kontenerach Docker i zapisuje wyniki w magazynie Blob Storage. W serii M4 Claude Code pracował na komputerze lokalnym: przesyłał przypadek do magazynu, zlecał obliczenia na maszynie i pobierał wyniki.

\Needspace{4.5cm}

| Zasób | Konfiguracja | Przeznaczenie |
|:------------------------|:----------------------------------------------------|:-----------------------------------------------|
| Maszyna wirtualna | `Standard_D4as_v4`: 4 vCPU, 16 GB, Ubuntu 24.04, Docker | program nadrzędny, obliczenia |
| Azure AI Foundry | wdrożenia `gpt-oss-120b` i `gpt-5.4` | modele językowe agentów |
| Blob Storage | kontenery `runs` i `m4-blind` | zapisy przebiegów i wyniki |
| Sieć | sieć wirtualna, publiczny adres IP, zapora | ruch przychodzący tylko przez SSH |
| Tożsamość zarządzana | role o ograniczonym zakresie | dostęp maszyny do modeli i magazynu bez kluczy |
| Budżet | 100 USD, alerty od 25 % do 90 % | kontrola kosztów |

Table: Zasoby utworzone w chmurze Azure. \label{tab:azure}

Maszyna wyłącza się samoczynnie po 30 min bezczynności. Godzina jej pracy kosztuje około 0,21 USD, a utrzymanie nieużywanego środowiska około 8,60 USD miesięcznie. Do 2 grudnia 2026 r. naliczono łącznie 43,07 USD, bez dwóch ostatnich przebiegów serii M3 i bez serii M4.

# Rozwój systemu

Pierwsze 22 przebiegi zakończyły się niepowodzeniem, między innymi dlatego, że usługa odrzucała wywołania narzędzi z nieprawidłowym znacznikiem formatu. Po wprowadzeniu ich odzyskiwania i modułu odczytu wyników zaliczono 2 z 5 przebiegów. W serii M2 dodano poprawianie plików z poprzedniej próby, kontrolę spójności planu, kontrolę zbieżności, pętle korekcyjne i moduł weryfikacji. W serii M3 zwiększono limity.

# Niepowodzenia systemu

System zaliczył wyłącznie zadania dotyczące wnęki (Rysunek \ref{fig:przebiegi}). Spośród 22 przebiegów serii M2 i M3 aż 15 zakończyło się przed oceną końcową, w tym 13 na etapach od planowania do konfiguracji. Kontrole zwykle wykrywały błąd, lecz agent nie potrafił go usunąć (Tabela \ref{tab:niepowodzenia}, Rysunek \ref{fig:bledne-siatki}).

![Wyniki przebiegów w poszczególnych seriach. W polach podano etap, na którym przebieg się zakończył, lub zgodność wyniku z danymi referencyjnymi. Pola puste oznaczają, że przebiegu nie wykonywano.\label{fig:przebiegi}](pl_przebiegi.pdf){width=100%}

\Needspace{5cm}

| Seria, zadanie | Działanie agenta | Wynik kontroli i skutek |
|:------------------------|:----------------------------------------------------------|:--------------------------------------------------|
| M2, rura | powierzchnie bez nazwy lub z kilkoma nazwami | niezgodność z opisem brzegów |
| M2, walec | błędne definicje sił i współczynników | przerwane obliczenie próbne |
| M2, wnęka, Re 1000 | wynik zaakceptowany przez moduł weryfikacji | błąd profili 7,2 % i 6,9 % przy tolerancji 5 % |
| M3, rura | dwa rozwiązania odesłane do poprawy | limit 4 h; rozwiązań nie oceniono |
| M3, walec (oba) | uszkodzone komórki, po zmianie opcji czworościany | trzy nieudane próby |
| M3, płyta | trzykrotnie to samo błędne wywołanie Gmsh | skrypt zakończony błędem |
| M3, uskok | błędny profil wlotowy, siatka o 8 973 komórkach | błąd 14,9 % przy tolerancji 8 % |

Table: Przykłady niepowodzeń systemu. Przyczyny ustalono na podstawie dzienników; obliczeniami potwierdzono je tylko dla uskoku. \label{tab:niepowodzenia}

\Needspace{2.2cm}

Najpoważniejszy jest przypadek uskoku, w którym system uznał błędny wynik za poprawny (Rysunek \ref{fig:bledne-wyniki}). Agent przypisał prędkości wlotowe do niewłaściwych miejsc, lecz ich średnia pozostała prawidłowa, więc żadna kontrola nie ujawniła błędu. Obliczenia sprawdzające wykazały przewagę błędu dyskretyzacji. Zawodna była też kontrola zbieżności: dla wnęki przy Re = 1000 w serii M3 agent złagodził kryterium z 10⁻¹⁰ do 10⁻⁴ i zadanie zaliczono mimo niepełnej zbieżności.

![Błędne siatki wygenerowane przez system w zestawieniu z poprawnymi siatkami serii M4.\label{fig:bledne-siatki}](pl_bledne_siatki.pdf){width=100%}

![Nieprawidłowe rozwiązania: uskok w serii M3 i wnęka przy Re = 1000 w serii M2. Na wykresie słupkowym punkt ponownego przylegania wyznaczono ze zmiany znaku prędkości w pierwszej warstwie komórek, stąd wartość 4,97 dla serii M4 zamiast 4,988 wyznaczonej z naprężeń stycznych.\label{fig:bledne-wyniki}](pl_bledne_wyniki.pdf){width=100%}

# Claude Code bez systemu wieloagentowego

Claude Code korzystał z tych samych programów, notatek, przykładów i kontroli zbieżności co system w serii M3. Różnił się modelem i organizacją pracy: jeden agent sam wybierał kolejne kroki, miał nieograniczoną liczbę prób lokalnych, do trzech pełnych obliczeń na zadanie i dostęp do własnych wcześniejszych prac. Wynik zgłaszał przed porównaniem z danymi referencyjnymi.

Agent sprawdzał geometrię i siatkę lokalnie, a dopiero potem zlecał obliczenia. Wykonał ich 14, w tym siedem powtórzeń, głównie w celu zbadania wpływu siatki; żadne nie zakończyło się błędem. Modele, siatki i zbieżność pokazano na Rysunkach \ref{fig:geometrie}–\ref{fig:zbieznosc}. Zaliczono wszystkie zadania (Tabela \ref{tab:wyniki}, Rysunek \ref{fig:bledy}), a profile i pola przepływu wykazują oczekiwane struktury (Rysunki \ref{fig:profile}–\ref{fig:pola2}).

\Needspace{7.5cm}

| Zadanie | Wielkość | Wynik | Referencja | Błąd | Tolerancja |
|:-----------------|:------------------------------|:----------|:-------------------|:------------|:-----------|
| Wnęka, Re = 100 | profil u | – | [1] | 0,5 % | 5 % |
| | profil v | – | [1] | 0,9 % | 5 % |
| Wnęka, Re = 1000 | profil u | – | [1] | 0,7 % | 5 % |
| | profil v | – | [1] | 1,8 % | 5 % |
| Rura, Re = 500 | profil prędkości | – | teoria | 0,15 % | 3 % |
| | spadek ciśnienia na 10 D | 1,607 Pa | 1,600 Pa | 0,4 % | 5 % |
| Walec, Re = 20 | współczynnik oporu $C_d$ | 2,004 | 2,025 [2] | 1,1 % | 4 % |
| | długość recyrkulacji $L/D$ | 0,905 | 0,93 [3] | 2,7 % | 10 % |
| Walec, Re = 100 | liczba Strouhala | 0,1636 | 0,16–0,17 [4], [5] | w zakresie | – |
| | średni współczynnik oporu | 1,322 | 1,34 | 1,3 % | 5 % |
| Uskok, Re = 100 | długość recyrkulacji $x_r/h$ | 4,988 | 5,11 [6], [7] | 2,4 % | 8 % |
| Płyta, Re = 10⁵ | współczynnik tarcia pow. $C_f$ | 0,00301 | 0,00297 (Blasius) | 1,3 % | 5 % |

Table: Wyniki serii M4 w porównaniu z danymi referencyjnymi. Błąd profilu jest największą różnicą bezwzględną odniesioną do prędkości ruchomej ścianki albo do prędkości w osi rury. \label{tab:wyniki}

![Modele geometryczne wygenerowane przez Claude Code. Skalę wybranych wymiarów zmieniono w celu poprawy czytelności.\label{fig:geometrie}](pl_geometrie.pdf){width=100%}

![Siatki obliczeniowe w serii M4; N oznacza liczbę komórek.\label{fig:siatki}](pl_siatki.pdf){width=100%}

![Przebieg zbieżności obliczeń ustalonych oraz względna zmiana wyników po zagęszczeniu siatki.\label{fig:zbieznosc}](pl_zbieznosc.pdf){width=92%}

![Błąd wyników odniesiony do tolerancji; wartości mniejsze od jedności oznaczają spełnienie kryterium. Rozwiązania kalibracyjne przygotowano bez udziału agentów systemu, ze znajomością danych referencyjnych.\label{fig:bledy}](pl_bledy.pdf){width=92%}

![Profile prędkości w porównaniu z danymi tablicowymi i rozwiązaniami teoretycznymi.\label{fig:profile}](pl_profile.pdf){width=100%}

![Współczynniki oporu i siły nośnej walca przy Re = 100 i naprężenia styczne na ściance za uskokiem.\label{fig:walec}](pl_walec_uskok.pdf){width=100%}

![Pola przepływu we wnęce z ruchomą ścianką i w rurze; $U_{\text{ść}}$ oznacza prędkość ruchomej ścianki.\label{fig:pola1}](pl_pola_1.pdf){width=100%}

![Pola przepływu wokół walca, za uskokiem i wzdłuż płaskiej płyty.\label{fig:pola2}](pl_pola_2.pdf){width=100%}

\newpage

# Wnioski

1. Pełna automatyzacja jest możliwa. Te same narzędzia i notatki, z którymi system na `gpt-5.4` zaliczył 2 z 7 zadań, wystarczyły Claude Code do zaliczenia 7 z 7. Ograniczeniem nie były więc narzędzia, lecz możliwości modelu i sposób organizacji jego pracy.
2. Udziału tych dwóch czynników nie rozdzielono, a możliwości modeli nie mierzono niezależnie. Claude Code pracował w korzystniejszych warunkach, a systemu nie uruchomiono z jego modelem.
3. Kontrole na ogół zatrzymywały błędne dane, lecz agent często nie potrafił ich naprawić. Ocena modułu weryfikacji nie zastępuje porównania z danymi referencyjnymi.

W seriach M3 i M4 każde zadanie wykonano raz, dlatego wyniki są obserwacjami, a nie wskaźnikami skuteczności. Zadania są klasycznymi przypadkami, które modele mogły poznać podczas uczenia, a tolerancje są szerokie. Niezależność oceny w serii M4 zapewniały reguły i audyt, a nie pełne zabezpieczenia techniczne. Treść zadań kontrolnych, oprogramowanie i niniejszy raport przygotowano z pomocą modelu Claude.

# Literatura {-}

\footnotesize\setlength{\parskip}{1pt}

[1] Ghia U., Ghia K. N., Shin C. T., *High-Re solutions for incompressible flow using the Navier-Stokes equations and a multigrid method*, Journal of Computational Physics 48(3), 1982, s. 387–411.

[2] Fornberg B., *A numerical study of steady viscous flow past a circular cylinder*, Journal of Fluid Mechanics 98(4), 1980, s. 819–855.

[3] Coutanceau M., Bouard R., *Experimental determination of the main features of the viscous flow in the wake of a circular cylinder in uniform translation. Part 1*, Journal of Fluid Mechanics 79(2), 1977, s. 231–256.

[4] Williamson C. H. K., *Oblique and parallel modes of vortex shedding in the wake of a circular cylinder at low Reynolds numbers*, Journal of Fluid Mechanics 206, 1989, s. 579–627.

[5] Park J., Kwon K., Choi H., *Numerical solutions of flow past a circular cylinder at Reynolds numbers up to 160*, KSME International Journal 12(6), 1998, s. 1200–1205.

[6] Katsoudas S. C., Chrimatopoulos G. T., Xenos M. A., Tzirtzilakis E. E., *A finite volume and Levenberg-Marquardt optimization framework for benchmarking MHD flows over backward-facing steps*, arXiv:2507.16509, 2025.

[7] Wei C. i in., *FFV-PINN: A fast physics-informed neural network with simplified finite volume discretization and residual correction*, arXiv:2603.24114, 2026 (zestawienie wartości innych autorów).
