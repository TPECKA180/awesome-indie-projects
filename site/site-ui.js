(() => {
  "use strict";
  const root = document.documentElement;
  const themeKey = "aip-theme";
  const languageKey = "aip-language";
  const readSetting = (key) => { try { return localStorage.getItem(key); } catch (_) { return null; } };
  const saveSetting = (key, value) => { try { localStorage.setItem(key, value); } catch (_) { /* private browsing can disable storage */ } };
  const savedTheme = readSetting(themeKey);
  if (savedTheme === "dark" || savedTheme === "light") root.dataset.theme = savedTheme;

  const labels = {
    en: {
      "nav.catalog": "Catalog", "nav.developers": "Developers", "nav.rules": "Rules", "nav.github": "GitHub", "nav.universe": "Project Universe",
      "home.eyebrow": "INDEPENDENT SOFTWARE · SEARCHED FAIRLY",
      "home.title": "Find the right tool.<br><em>Describe what you need.</em>",
      "home.lead": "Search independent GitHub software in everyday language. AIP matches your request against project details in your browser. Popularity does not boost a result.",
      "home.searchLabel": "Describe what you need", "home.searchPlaceholder": "Try “compress a video without losing much quality”",
      "home.searchButton": "Search", "home.searchHint": "Use a sentence, a feature, or a problem.",
      "home.examples": "Try a search", "home.exampleCompress": "Compress video without noticeable quality loss", "home.projects": "projects in the catalog", "home.stars": "minimum stars required", "home.price": "free to submit",
      "home.fairTitle": "Discovery by fit, not fame", "home.fairBody": "Every project can be found through its features and description. Stars and follower counts do not influence ranking.",
      "home.index": "Index", "home.indexValue": "Independent GitHub projects", "home.searchKind": "Search", "home.searchKindValue": "Private · in your browser",
      "home.categories": "Explore categories", "home.allCategories": "View all projects →", "home.aboutTitle": "A catalog built for independent software",
      "home.aboutText": "AIP is a community catalog of software hosted on GitHub. Search is performed on this page using the published catalog; no query is sent to a search service.",
      "home.submit": "Submit a project", "home.browse": "Browse the catalog", "home.universe": "EXPLORE THE UNIVERSE", "home.universeTeaser": "Discover independent software in a living 3D universe.", "catalog.title": "Find a project", "catalog.filters": "Refine your search",
      "catalog.query": "Search by need or feature", "catalog.category": "Category", "catalog.tags": "Topics", "catalog.language": "Programming language",
      "catalog.license": "License", "catalog.any": "Match any topic", "catalog.submit": "Search projects", "catalog.count": "projects listed",
      "catalog.placeholder": "Project, task, feature…", "catalog.add": "Add", "catalog.previous": "Previous", "catalog.next": "Next",
      "catalog.resultNote": "Ranked against the published catalog · no popularity boost", "catalog.clientNote": "Search indexes run in your browser. Queries are not sent to GitHub or another search service.",
      "catalog.empty": "Describe what you need or choose a filter to get started.",
      "universe.eyebrow": "AIP · PROJECT UNIVERSE", "universe.title": "Explore the universe of independent software", "universe.back": "Back to catalog", "universe.fullscreen": "Full screen",
      "universe.searchLabel": "Search projects in the universe", "universe.searchPlaceholder": "Search projects, topics, developers, languages", "universe.mode": "Mode",
      "universe.galaxy": "Galaxy", "universe.neural": "Neural", "universe.orbit": "Orbit", "universe.cinematic": "Cinematic", "universe.loading": "Preparing the map…",
      "universe.unavailable": "The 3D universe could not start.", "universe.errorHint": "Your catalog is still available in the regular search.", "universe.stars": "projects", "universe.constellations": "constellations",
      "universe.connections": "connections", "universe.move": "move", "universe.vertical": "up / down", "universe.boost": "boost", "universe.rotate": "rotate universe", "universe.look": "look around",
      "universe.mouseFlight": "Mouse flight", "universe.overview": "Overview", "universe.random": "Random flight", "universe.screenshot": "Save view", "universe.map": "THE MAP",
      "universe.constellationList": "Constellations", "universe.language": "Programming language", "universe.allLanguages": "All languages", "universe.starRange": "GitHub stars",
      "universe.developer": "Developer Galaxy", "universe.allDevelopers": "All developers", "universe.hideInterface": "Hide interface", "universe.showInterface": "Show interface", "universe.timeTravel": "Time travel · history is accumulating",
      "universe.autoPilot": "Auto Pilot", "universe.historyTitle": "Catalog history", "universe.historyDate": "Snapshot date", "universe.historyNote": "History contains compact catalog summaries; old full map copies are not stored.",
      "universe.anyStars": "Any count", "universe.hiddenGems": "Hidden gems · under 100 stars", "universe.newborn": "Newborn stars · listed in 30 days", "universe.archived": "Archived projects",
      "universe.supernova": "Supernova · growth history unavailable", "universe.clearFilters": "Clear filters", "universe.selected": "SELECTED STAR", "universe.selectStar": "Select a star",
      "universe.topics": "Topics", "universe.languagesTitle": "Languages", "universe.connectionsTitle": "Related projects", "universe.openRepository": "Open repository", "universe.viewProject": "Project page",
      "universe.focus": "Focus", "universe.orbitAction": "Orbit", "universe.follow": "Follow a connection", "universe.compare": "Add to compare", "universe.share": "Share location",
      "universe.quality": "Quality", "universe.low": "Low", "universe.medium": "Medium", "universe.high": "High", "universe.ultra": "Ultra", "universe.auto": "Auto",
      "universe.speed": "Flight speed", "universe.cinematicTour": "Cinematic journey", "universe.discoveryJourney": "Discovery journey", "universe.builtFor": "Built from catalog projects"
    },
    ru: {
      "nav.catalog": "Каталог", "nav.developers": "Разработчики", "nav.rules": "Правила", "nav.github": "GitHub", "nav.universe": "Вселенная проектов",
      "home.eyebrow": "НЕЗАВИСИМОЕ ПО · ЧЕСТНЫЙ ПОИСК",
      "home.title": "Найдите подходящий инструмент.<br><em>Опишите, что вам нужно.</em>",
      "home.lead": "Ищите независимые GitHub-проекты обычными словами. AIP сопоставляет запрос с описаниями проектов прямо в браузере. Популярность не повышает позицию.",
      "home.searchLabel": "Опишите задачу или нужную программу", "home.searchPlaceholder": "Например: сжать видео без заметной потери качества",
      "home.searchButton": "Найти", "home.searchHint": "Можно написать предложение, функцию или проблему.",
      "home.examples": "Попробуйте запрос", "home.exampleCompress": "Сжать видео без заметной потери качества", "home.projects": "проектов в каталоге", "home.stars": "звёзд минимум", "home.price": "подача бесплатна",
      "home.fairTitle": "Подходящая программа, а не самая популярная", "home.fairBody": "Проекты находятся по функциям и описаниям. Звёзды и число подписчиков не влияют на ранжирование.",
      "home.index": "Индекс", "home.indexValue": "Независимые GitHub-проекты", "home.searchKind": "Поиск", "home.searchKindValue": "Локально · в браузере",
      "home.categories": "Категории", "home.allCategories": "Все проекты →", "home.aboutTitle": "Каталог независимых программ",
      "home.aboutText": "AIP — каталог программ с GitHub. Поиск выполняется на этой странице по опубликованному каталогу; запросы не отправляются сторонним поисковым сервисам.",
      "home.submit": "Добавить проект", "home.browse": "Открыть каталог", "home.universe": "ИССЛЕДОВАТЬ ВСЕЛЕННУЮ", "home.universeTeaser": "Откройте независимое ПО в живой 3D-вселенной.", "catalog.title": "Найти проект", "catalog.filters": "Настроить поиск",
      "catalog.query": "Поиск по задаче или функции", "catalog.category": "Категория", "catalog.tags": "Темы", "catalog.language": "Язык программирования",
      "catalog.license": "Лицензия", "catalog.any": "Любая из тем", "catalog.submit": "Найти проекты", "catalog.count": "проектов в каталоге",
      "catalog.placeholder": "Название, задача, функция…", "catalog.add": "Добавить", "catalog.previous": "Назад", "catalog.next": "Дальше",
      "catalog.resultNote": "Ранжирование по данным каталога · без бонуса за популярность", "catalog.clientNote": "Поисковый индекс работает в браузере. Запрос не отправляется в GitHub или сторонний поисковик.",
      "catalog.empty": "Опишите задачу или выберите фильтр.", "catalog.noResults": "По этим фильтрам проекты не найдены.",
      "universe.eyebrow": "AIP · ВСЕЛЕННАЯ ПРОЕКТОВ", "universe.title": "Исследуйте вселенную независимых программ", "universe.back": "Вернуться в каталог", "universe.fullscreen": "На весь экран",
      "universe.searchLabel": "Поиск проектов во вселенной", "universe.searchPlaceholder": "Проект, тема, разработчик или язык", "universe.mode": "Режим",
      "universe.galaxy": "Галактика", "universe.neural": "Сеть", "universe.orbit": "Орбита", "universe.cinematic": "Кино",
      "universe.loading": "Подготавливаем карту…", "universe.unavailable": "Не удалось запустить 3D-вселенную.", "universe.errorHint": "Обычный поиск по каталогу по-прежнему доступен.",
      "universe.stars": "проектов", "universe.constellations": "созвездий", "universe.connections": "связей", "universe.move": "движение", "universe.vertical": "вверх / вниз",
      "universe.boost": "ускорение", "universe.rotate": "вращение вселенной", "universe.look": "обзор", "universe.mouseFlight": "Полёт мышью", "universe.overview": "Общий вид", "universe.random": "Случайный полёт",
      "universe.screenshot": "Сохранить вид", "universe.map": "КАРТА", "universe.constellationList": "Созвездия", "universe.language": "Язык программирования", "universe.allLanguages": "Все языки",
      "universe.starRange": "Звёзды GitHub", "universe.anyStars": "Любое число", "universe.hiddenGems": "Скрытые жемчужины · до 100 звёзд", "universe.newborn": "Новые звёзды · добавлены за 30 дней",
      "universe.archived": "Архивные проекты", "universe.supernova": "Сверхновая · история роста недоступна", "universe.clearFilters": "Сбросить фильтры", "universe.selected": "ВЫБРАННАЯ ЗВЕЗДА",
      "universe.developer": "Галактика разработчиков", "universe.allDevelopers": "Все разработчики", "universe.hideInterface": "Скрыть интерфейс", "universe.showInterface": "Показать интерфейс", "universe.timeTravel": "Перемотка времени · история накапливается",
      "universe.autoPilot": "Автопилот", "universe.historyTitle": "История каталога", "universe.historyDate": "Дата снимка", "universe.historyNote": "История хранит компактные сводки каталога без полных копий старых карт.",
      "universe.selectStar": "Выберите звезду", "universe.topics": "Темы", "universe.languagesTitle": "Языки", "universe.connectionsTitle": "Похожие проекты",
      "universe.openRepository": "Открыть репозиторий", "universe.viewProject": "Страница проекта", "universe.focus": "Фокус", "universe.orbitAction": "Орбита",
      "universe.follow": "Следовать по связи", "universe.compare": "Сравнить", "universe.share": "Поделиться местом", "universe.quality": "Качество", "universe.low": "Низкое",
      "universe.medium": "Среднее", "universe.high": "Высокое", "universe.ultra": "Ультра", "universe.auto": "Авто", "universe.speed": "Скорость полёта",
      "universe.cinematicTour": "Кинематографический маршрут", "universe.discoveryJourney": "Путешествие открытий", "universe.builtFor": "На основе проектов каталога"
    }
  };

  function applyLanguage(language, notify = true) {
    const active = labels[language] ? language : "en";
    root.lang = active;
    saveSetting(languageKey, active);
    document.querySelectorAll("[data-i18n]").forEach((element) => {
      const value = labels[active][element.dataset.i18n];
      if (value) element.innerHTML = value;
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((element) => {
      const value = labels[active][element.dataset.i18nPlaceholder];
      if (value) element.placeholder = value;
    });
    document.querySelectorAll("[data-i18n-aria]").forEach((element) => {
      const value = labels[active][element.dataset.i18nAria];
      if (value) element.setAttribute("aria-label", value);
    });
    document.querySelectorAll("[data-query-en][data-query-ru]").forEach((element) => {
      element.dataset.query = active === "ru" ? element.dataset.queryRu : element.dataset.queryEn;
    });
    const button = document.getElementById("language-toggle");
    if (button) { button.textContent = active.toUpperCase(); button.setAttribute("aria-label", active === "en" ? "Switch language to Russian" : "Переключить язык на английский"); }
    if (notify) document.dispatchEvent(new CustomEvent("aip:languagechange", {detail:{language:active}}));
  }

  const themeButton = document.getElementById("theme-toggle");
  if (themeButton) themeButton.addEventListener("click", () => {
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    saveSetting(themeKey, next);
    themeButton.setAttribute("aria-label", next === "dark" ? "Switch to light theme" : "Switch to dark theme");
    themeButton.innerHTML = next === "dark" ? "☼" : "◐";
  });
  if (themeButton) {
    const dark = root.dataset.theme === "dark";
    themeButton.innerHTML = dark ? "☼" : "◐";
    themeButton.setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
  }

  const languageButton = document.getElementById("language-toggle");
  const selectedLanguage = readSetting(languageKey) || "en";
  applyLanguage(selectedLanguage, false);
  if (languageButton) languageButton.addEventListener("click", () => applyLanguage(root.lang === "ru" ? "en" : "ru"));

  const searchForm = document.getElementById("home-search");
  const input = document.getElementById("home-query");
  if (searchForm && input) {
    const suggestions = document.getElementById("home-suggestions");
    const suggestionPhrases = {
      en: [
        "Free screen recorder for Linux", "Compress video without noticeable quality loss",
        "Alternative to Photoshop, not GIMP", "GPU temperature monitor with automatic shutdown",
        "Create Android games without building an engine", "Offline note-taking app with markdown",
        "Free archive manager for Windows", "Image editor for Linux",
        "Find deleted files on an external drive", "Extract audio from a video file"
      ],
      ru: [
        "Бесплатная запись экрана для Linux", "Сжать видео без заметной потери качества",
        "Альтернатива Photoshop, не GIMP", "Монитор температуры GPU с автоматическим выключением",
        "Создание игр для Android без собственного движка", "Заметки Markdown без интернета",
        "Бесплатный архиватор для Windows", "Редактор изображений для Linux",
        "Найти удалённые файлы на внешнем диске", "Извлечь аудио из видео"
      ]
    };
    let activeSuggestion = -1;
    const hideSuggestions = () => {
      if (!suggestions) return;
      suggestions.hidden = true;
      suggestions.replaceChildren();
      input.setAttribute("aria-expanded", "false");
      activeSuggestion = -1;
    };
    const showSuggestions = () => {
      if (!suggestions) return;
      const query = input.value.trim().toLocaleLowerCase();
      if (query.length < 2) { hideSuggestions(); return; }
      const words = query.split(/\s+/).filter((word) => word.length > 1);
      const activeLanguage = root.lang === "ru" ? "ru" : "en";
      const matches = suggestionPhrases[activeLanguage].filter((phrase) => {
        const candidate = phrase.toLocaleLowerCase();
        return candidate.includes(query) || words.some((word) => candidate.includes(word));
      }).slice(0, 5);
      suggestions.replaceChildren();
      for (const phrase of matches) {
        const option = document.createElement("button");
        option.type = "button";
        option.className = "search-suggestion";
        option.setAttribute("role", "option");
        option.setAttribute("aria-selected", "false");
        option.textContent = phrase;
        option.addEventListener("click", () => {
          input.value = phrase;
          resize();
          hideSuggestions();
          input.focus();
        });
        suggestions.append(option);
      }
      suggestions.hidden = matches.length === 0;
      input.setAttribute("aria-expanded", String(matches.length > 0));
      activeSuggestion = -1;
    };
    const selectSuggestion = (index) => {
      const options = [...(suggestions?.querySelectorAll("[role=option]") || [])];
      if (!options.length) return false;
      activeSuggestion = (index + options.length) % options.length;
      options.forEach((option, position) => option.setAttribute("aria-selected", String(position === activeSuggestion)));
      options[activeSuggestion].scrollIntoView({ block: "nearest" });
      return true;
    };
    const resize = () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 180)}px`; };
    input.addEventListener("input", () => { resize(); showSuggestions(); });
    input.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown" && !suggestions?.hidden) { event.preventDefault(); selectSuggestion(activeSuggestion + 1); return; }
      if (event.key === "ArrowUp" && !suggestions?.hidden) { event.preventDefault(); selectSuggestion(activeSuggestion - 1); return; }
      if (event.key === "Escape") { hideSuggestions(); return; }
      if (event.key === "Enter" && activeSuggestion >= 0 && !suggestions?.hidden) {
        event.preventDefault();
        const selected = suggestions.querySelectorAll("[role=option]")[activeSuggestion];
        if (selected) { input.value = selected.textContent; resize(); hideSuggestions(); }
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") searchForm.requestSubmit();
    });
    searchForm.addEventListener("submit", hideSuggestions);
    document.addEventListener("click", (event) => { if (!searchForm.contains(event.target)) hideSuggestions(); });
    document.querySelectorAll("[data-query]").forEach((button) => button.addEventListener("click", () => {
      input.value = button.dataset.query || "";
      resize();
      input.focus();
    }));
  }
})();
