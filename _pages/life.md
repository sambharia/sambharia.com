---
layout: life
title: Life, lately
id: life
permalink: /life/
description: "A small window into Siddharth's days — fitness, lifting, reading, listening, shipping, and life in Bengaluru."
---

{% assign life = site.data.life %}
{% assign fitness_today = site.time | date: "%Y-%m-%d" %}
{% assign reading_pct = life.reading.progress_pct %}
{% assign visited_count = life.location.visited | size %}
{% assign lifting_peak = life.lifting.week | map: "value" | sort | last %}
{% if lifting_peak == nil or lifting_peak == 0 %}{% assign lifting_peak = 1 %}{% endif %}
{% assign x_peak = life.x.daily | map: "views" | sort | last %}
{% if x_peak == nil or x_peak == 0 %}{% assign x_peak = 1 %}{% endif %}
{% assign site_peak = life.site.daily | map: "views" | sort | last %}
{% if site_peak == nil or site_peak == 0 %}{% assign site_peak = 1 %}{% endif %}
{% assign featured_photo = site.data.photos | where: "featured", true | first %}
{% if featured_photo == nil %}{% assign featured_photo = site.data.photos | first %}{% endif %}

<div class="bento" id="life-grid">

  <article class="tile tile--location" aria-labelledby="location-card-label">
    <div class="tile-inner tile-inner--media">
      <div class="location-map">
        <img src="{{ life.location.map | relative_url }}" alt="{{ life.location.map_alt | escape }}" loading="eager" decoding="async">
        <span class="location-pin" aria-hidden="true"></span>
        <p class="location-city">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"></path><circle cx="12" cy="10" r="2.5"></circle></svg>
          <span id="location-card-label">{{ life.location.display }}</span>
        </p>
      </div>
      <div class="location-foot">
        <span class="location-travel" title="Visited: {{ life.location.visited | map: 'name' | join: ', ' }}">Visited &middot; {{ visited_count }} countries</span>
        <a class="location-attribution" href="{{ life.location.attribution_url }}" target="_blank" rel="noopener" title="{{ life.location.attribution }}">{{ life.location.attribution }}</a>
      </div>
    </div>
  </article>

  <article class="tile tile--photos">
    <div class="tile-inner tile-inner--media">
      <header class="tile-head tile-head--overlay">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h3l1.5-2h7L17 7h3a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2Z"></path><circle cx="12" cy="13" r="3.5"></circle></svg>
          Photos
        </h2>
        <a class="tile-chip chip-link" href="{{ '/photos/' | relative_url }}">{{ site.data.photos | size }} photos <span aria-hidden="true">&#8599;</span></a>
      </header>
      {% if featured_photo %}
      <a class="photos-feature" href="{{ '/photos/' | relative_url }}" aria-label="View the photos gallery: {{ featured_photo.caption | escape }}">
        <img src="{{ featured_photo.src | relative_url }}" alt="{{ featured_photo.alt | escape }}" loading="eager" decoding="async">
        <span class="photos-feature-caption">{{ featured_photo.caption }}</span>
      </a>
      {% endif %}
    </div>
  </article>

  <article class="tile tile--fitness{% if life.fitness.sample %} tile--unconnected{% endif %}">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><circle cx="12" cy="12" r="5"></circle><circle cx="12" cy="12" r="1"></circle></svg>
          Fitness
        </h2>
      </header>
      {% if life.fitness.sample %}
        <div class="tile-empty">
          <span class="tile-chip chip-soft">Not connected</span>
          <p>Daily Fitness totals appear after the Health Shortcut connects.</p>
        </div>
      {% else %}
        <div class="fitness-rings" role="img" aria-label="Fitness goals for {{ life.fitness.today_date | date: '%B %-d, %Y' }}. Steps: {{ life.fitness.today | default: 'Not available' }} of {{ life.fitness.goals.steps }} steps. Active Energy: {{ life.fitness.today_active_energy_kcal | default: 'Not available' }} of {{ life.fitness.goals.active_energy_kcal }} kilocalories. Walking/Running Distance: {{ life.fitness.today_distance_km | default: 'Not available' }} of {{ life.fitness.goals.distance_km }} kilometres. Weekly history: {{ life.fitness.history | size }} days of Steps, {{ life.fitness.active_energy_history | size }} days of Active Energy, {{ life.fitness.distance_history | size }} days of Walking/Running Distance.">
          {% assign steps_pct = life.fitness.goal_progress_pct.steps | default: 0 %}
          {% assign energy_pct = life.fitness.goal_progress_pct.active_energy_kcal | default: 0 %}
          {% assign distance_pct = life.fitness.goal_progress_pct.distance_km | default: 0 %}
          <svg class="fitness-rings-svg" viewBox="0 0 160 160" aria-hidden="true" focusable="false">
            <g class="fitness-ring fitness-ring--steps" transform="rotate(-90 80 80)">
              <circle class="fitness-ring-track" cx="80" cy="80" r="64"></circle>
              <circle class="fitness-ring-progress" cx="80" cy="80" r="64" pathLength="100" stroke-dasharray="{{ steps_pct }} 100"></circle>
            </g>
            <g class="fitness-ring fitness-ring--active-energy" transform="rotate(-90 80 80)">
              <circle class="fitness-ring-track" cx="80" cy="80" r="49"></circle>
              <circle class="fitness-ring-progress" cx="80" cy="80" r="49" pathLength="100" stroke-dasharray="{{ energy_pct }} 100"></circle>
            </g>
            <g class="fitness-ring fitness-ring--distance" transform="rotate(-90 80 80)">
              <circle class="fitness-ring-track" cx="80" cy="80" r="34"></circle>
              <circle class="fitness-ring-progress" cx="80" cy="80" r="34" pathLength="100" stroke-dasharray="{{ distance_pct }} 100"></circle>
            </g>
          </svg>
        </div>
        <div class="fitness-steps">
          <span class="fitness-steps-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 16c0-1.1.9-2 2-2h1.5a2 2 0 0 1 2 2v2a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-2ZM14.5 8c0-1.1.9-2 2-2H18a2 2 0 0 1 2 2v2a2 2 0 0 1-2 2h-1.5a2 2 0 0 1-2-2V8Z"></path><path d="M6.5 14V9.5M12 11v3M17.5 16v-4.5"></path></svg>
          </span>
          <strong data-format="number">{{ life.fitness.today }}</strong>
          <span class="fitness-steps-label">steps &middot; {{ life.fitness.today_date | date: "%b %-d" }}</span>
        </div>
        <div class="fitness-secondary">
          <span><i class="fitness-dot fitness-dot--energy" aria-hidden="true"></i>{{ life.fitness.today_active_energy_kcal }} kcal</span>
          <span><i class="fitness-dot fitness-dot--distance" aria-hidden="true"></i>{{ life.fitness.today_distance_km }} km</span>
          <span class="fitness-streak">{{ life.fitness.streak_days }}-day streak</span>
        </div>
      {% endif %}
    </div>
  </article>

  <article class="tile tile--weather{% if life.weather.sample %} tile--unconnected{% endif %}" aria-labelledby="weather-card-label">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label" id="weather-card-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17.5 19H7a5 5 0 1 1 1.7-9.7A6 6 0 0 1 20 12.5 3.3 3.3 0 0 1 17.5 19Z"></path></svg>
          Weather
        </h2>
      </header>
      {% if life.weather.sample %}
        <div class="tile-empty">
          <span class="tile-chip chip-soft">Not connected</span>
          <p>City-level conditions appear after the local sync connects.</p>
        </div>
      {% else %}
        <div class="weather-main">
          <span class="weather-temp">{{ life.weather.temperature_c }}&deg;C</span>
          <span class="weather-symbol" role="img" aria-label="{% if life.weather.is_day %}Daytime{% else %}Nighttime{% endif %}: {{ life.weather.condition | escape }}">
            {% if life.weather.weather_code <= 1 %}
              {% if life.weather.is_day %}
                <svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="32" cy="32" r="12" fill="currentColor" fill-opacity=".12"></circle><path d="M32 5v8M32 51v8M5 32h8M51 32h8M13 13l6 6M45 45l6 6M13 51l6-6M45 19l6-6"></path></svg>
              {% else %}
                <svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M52 39A23 23 0 0 1 25 12a23 23 0 1 0 27 27Z" fill="currentColor" fill-opacity=".1"></path></svg>
              {% endif %}
            {% elsif life.weather.weather_code <= 48 %}
              <svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M47 50H18a12 12 0 1 1 4-23 15 15 0 0 1 28 7 8 8 0 0 1-3 16Z" fill="currentColor" fill-opacity=".08"></path></svg>
            {% else %}
              <svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M46 41H17a11 11 0 1 1 4-21 14 14 0 0 1 26 6 8 8 0 0 1-1 15Z" fill="currentColor" fill-opacity=".08"></path><path d="m21 48-2 7M32 48l-2 7M43 48l-2 7"></path></svg>
            {% endif %}
          </span>
        </div>
        <p class="weather-condition">{{ life.weather.condition }}</p>
        <p class="weather-meta">Feels {{ life.weather.feels_like_c }}&deg;C &middot; {{ life.weather.humidity_pct }}% humidity</p>
        <p class="weather-meta weather-source">{{ life.location.display }} &middot; <a class="weather-source-link" href="https://open-meteo.com/" target="_blank" rel="noopener" title="Open-Meteo · updated {{ life.weather.updated_at | date: '%b %-d, %H:%M' }}">Open-Meteo</a> &middot; <time datetime="{{ life.weather.updated_at }}">{{ life.weather.updated_at | date: "%b %-d" }}</time></p>
      {% endif %}
    </div>
  </article>

  <article class="tile tile--music{% if life.music.sample %} tile--unconnected{% endif %}" id="music-card" style="--art-a: {{ life.music.art_from | default: '#ff9966' }}; --art-b: {{ life.music.art_to | default: '#5b3df5' }};">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12h2l2-6 3 12 3-16 3 14 2-8 2 4h2"></path></svg>
          Listening
        </h2>
      </header>
      {% if life.music.sample %}
        <div class="tile-empty">
          <span class="tile-chip chip-soft">Not connected</span>
          <p>Songs on repeat appear when the public YouTube Music profile is configured.</p>
          <p class="music-preview-note">Click the artwork for a 30-sec preview once connected.</p>
        </div>
      {% else %}
        <div class="music-art">
          <div class="vinyl" aria-hidden="true"><span class="vinyl-label"></span></div>
          <button class="album-sleeve music-play{% unless life.music.art_url and life.music.art_url != '' %} album-sleeve--empty{% endunless %}" type="button" data-video-id="{{ life.music.video_id }}" aria-label="Play preview of {{ life.music.title | escape }}" aria-pressed="false" title="Play / pause 30-sec preview">
            {% if life.music.art_url and life.music.art_url != '' %}<img class="album-cover" src="{{ '/assets/images/life/listening-art.jpg' | relative_url }}?v={{ site.time | date: '%s' }}" data-art-fallback="{{ life.music.art_url | replace: 'w120-h120', 'w400-h400' }}" alt="Album artwork for {{ life.music.title | escape }}" loading="eager" decoding="async" onerror="if(!this.dataset.retried){this.dataset.retried='1';this.src=this.dataset.artFallback;}else{this.style.display='none';}">{% else %}<span class="album-glyph" aria-hidden="true">&#9835;</span>{% endif %}
            <span class="music-play-icon" aria-hidden="true"><svg class="icon-play" viewBox="0 0 24 24"><path d="m8 5 11 7-11 7Z"></path></svg><svg class="icon-pause" viewBox="0 0 24 24"><path d="M7 5h4v14H7zM14 5h4v14h-4z"></path></svg></span>
          </button>
        </div>
        <div class="music-info">
          <h3 class="music-title" id="music-title"><a class="music-title-link" href="{{ life.music.url }}" target="_blank" rel="noopener" title="Open full track on YouTube Music">{{ life.music.title }}</a></h3>
          <p class="music-artist" id="music-artist">{% if life.music.artist_url %}<a class="music-part-link" href="{{ life.music.artist_url }}" target="_blank" rel="noopener">{{ life.music.artist }}</a>{% else %}{{ life.music.artist }}{% endif %}{% if life.music.album %} <span class="music-album-separator" aria-hidden="true"> &middot; </span>{% if life.music.album_url %}<a class="music-part-link music-album-link" href="{{ life.music.album_url }}" target="_blank" rel="noopener">{{ life.music.album }}</a>{% else %}{{ life.music.album }}{% endif %}{% endif %}</p>
        </div>
        <div class="music-recent">
          <p class="mini-label">On repeat</p>
          <ol class="recent-list" id="recent-list">
            {% for track in life.music.recent %}
              <li>
                <a class="recent-track-link" href="{{ track.url | default: life.music.channel_url }}" target="_blank" rel="noopener"{% if track.url %} title="Open {{ track.title | escape }} on YouTube Music"{% endif %}>
                  <span class="recent-title">{{ track.title }}</span>
                  <span class="recent-artist">{{ track.artist }}</span>
                </a>
              </li>
            {% endfor %}
          </ol>
        </div>
      {% endif %}
    </div>
  </article>

  <article class="tile tile--shipping{% if life.contributions.sample %} tile--unconnected{% endif %}">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m16 18 6-6-6-6M8 6l-6 6 6 6"></path></svg>
          Shipping
        </h2>
        <a class="tile-chip chip-link" href="https://github.com/{{ life.shipping.github_username }}" target="_blank" rel="noopener">@{{ life.shipping.github_username }}</a>
      </header>
      {% if life.contributions.sample %}
        <div class="tile-empty">
          <span class="tile-chip chip-soft">Not connected</span>
          <p>Public GitHub activity appears after the contribution sync succeeds.</p>
        </div>
      {% else %}
        <div class="shipping-main">
          <span class="big-number" data-shipping="events" data-format="number">{{ life.shipping.events_this_week }}</span>
          <span class="unit">public events this week</span>
        </div>
        <div class="contribution-wrap">
          <div class="contribution-graph" id="contribution-graph" role="img" aria-label="GitHub contributions over the last year"></div>
        </div>
        <p class="contribution-caption"><span>last year</span><span id="contribution-total"></span></p>
      {% endif %}
    </div>
  </article>

  <article class="tile tile--lifting{% if life.lifting.sample %} tile--unconnected{% endif %}">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6.5 6.5v11M3.5 9v5M17.5 6.5v11M20.5 9v5M6.5 12h11"></path><path d="M1.5 10.5v2M22.5 10.5v2"></path></svg>
          Lifting
        </h2>
      </header>
      {% if life.lifting.sample %}
        <div class="tile-empty">
          <span class="tile-chip chip-soft">Not connected</span>
          <p>Weekly workouts appear after the local Hevy sync connects.</p>
        </div>
      {% else %}
        <div class="lifting-main">
          <span class="big-number" data-format="number">{{ life.lifting.volume_week_kg }}</span><span class="unit">kg</span>
          <p class="tile-sub">lifted this week</p>
        </div>
        <div class="bar-chart bar-chart--lifting" role="img" aria-label="Weight lifted per day this week">
          {% for day in life.lifting.week %}
            {% assign h = day.value | times: 100.0 | divided_by: lifting_peak | round %}
            <div class="bar-col{% if forloop.index0 == life.lifting.today_index %} is-today{% endif %}{% if day.value == 0 %} is-empty{% endif %}">
              <div class="bar-track">
                <span class="bar-fill" style="height: {{ h }}%;" tabindex="0" role="img" aria-label="{{ day.date }}: {{ day.value }} kg lifted" title="{{ day.date }} · {{ day.value }} kg lifted" data-tooltip="{{ day.date }} · {{ day.value }} kg lifted"></span>
              </div>
              <span class="bar-label">{{ day.day }}</span>
            </div>
          {% endfor %}
        </div>
        <div class="sessions">
          <div class="session-dots" aria-hidden="true">
            {% for i in (1..life.lifting.sessions_target) %}
              <span class="session-dot{% if i <= life.lifting.sessions_week %} is-filled{% endif %}"></span>
            {% endfor %}
          </div>
          <span class="session-caption">{{ life.lifting.sessions_week }}/{{ life.lifting.sessions_target }} sessions</span>
        </div>
        <p class="tile-foot" title="PR: {{ life.lifting.personal_best.exercise }} {{ life.lifting.personal_best.weight_kg }}kg &times; {{ life.lifting.personal_best.reps }}">PR {{ life.lifting.personal_best.exercise }} &middot; {{ life.lifting.personal_best.weight_kg }}kg &times; {{ life.lifting.personal_best.reps }}</p>
      {% endif %}
    </div>
  </article>

  <article class="tile tile--socials">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"></circle><path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8"></path></svg>
          Socials
        </h2>
      </header>
      <ul class="social-list">
        {% for link in life.socials.links %}
          {% assign slug = link.label | downcase %}
          <li>
            <a class="social-link social-link--{{ slug }}" href="{{ link.url }}"{% unless link.url contains "mailto:" %} target="_blank"{% endunless %} rel="noopener" aria-label="{{ link.label }} — {{ link.handle }}" title="{{ link.label }} · {{ link.handle }}" data-tooltip="{{ link.label }} · {{ link.handle }}">
              {% if slug == "x" %}
                <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M18.9 2H22l-7.6 8.7L23 22h-6.8l-5.3-7-6.1 7H1.7l8.2-9.4L1 2h6.9l4.8 6.4L18.9 2Zm-1.2 18h1.9L6.4 3.9H4.4L17.7 20Z"/></svg>
              {% elsif slug == "github" %}
                <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 1.8a10.4 10.4 0 0 0-3.3 20.2c.5.1.7-.2.7-.5v-2.1c-2.9.6-3.5-1.2-3.5-1.2-.5-1.2-1.2-1.5-1.2-1.5-.9-.7.1-.7.1-.7 1 .1 1.6 1.1 1.6 1.1.9 1.6 2.5 1.1 3.1.9.1-.7.4-1.1.7-1.4-2.3-.3-4.8-1.2-4.8-5.2 0-1.2.4-2.1 1.1-2.8-.1-.3-.5-1.4.1-2.9 0 0 .9-.3 2.9 1.1a10 10 0 0 1 5.2 0c2-1.4 2.9-1.1 2.9-1.1.6 1.5.2 2.6.1 2.9.7.7 1.1 1.6 1.1 2.8 0 4-2.5 4.9-4.8 5.2.4.4.7 1.1.7 2.2v3.2c0 .3.2.6.7.5A10.4 10.4 0 0 0 12 1.8Z"/></svg>
              {% elsif slug == "linkedin" %}
                <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M4.98 3.5A2.5 2.5 0 1 1 5 8.5a2.5 2.5 0 0 1 0-5ZM2.5 10h5v11.5h-5V10Zm7.5 0h4.8v1.6h.1c.7-1.2 2.3-2 4.2-2 4 0 4.4 2.4 4.4 6v5.9h-5V16c0-1.5-.2-3.1-2-3.1s-2.2 1.3-2.2 3v5.6h-5V10Z"/></svg>
              {% else %}
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2.5" y="4.5" width="19" height="15" rx="2.5"></rect><path d="m3 6 9 7 9-7"></path></svg>
              {% endif %}
            </a>
          </li>
        {% endfor %}
      </ul>
    </div>
  </article>

  </article>



  <article class="tile tile--reading{% if life.reading.sample %} tile--unconnected{% endif %}">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z"></path></svg>
          Reading
        </h2>
      </header>
      {% if life.reading.sample %}
        <div class="tile-empty">
          <span class="tile-chip chip-soft">Not connected</span>
          <p>Current Reading progress appears after the local Apple Books sync connects.</p>
        </div>
      {% else %}
        <div class="book-row">
          <div class="book-cover{% if life.reading.cover_url %} has-cover{% endif %}">
            {% if life.reading.cover_url %}<img src="{{ life.reading.cover_url | relative_url }}" alt="Cover of {{ life.reading.title | escape }}" loading="lazy">{% else %}<span class="book-cover-mark" aria-hidden="true"></span><span class="book-cover-ribbon" aria-hidden="true"></span>{% endif %}
          </div>
          <div class="book-meta">
            <h3 class="book-title">{{ life.reading.title }}</h3>
            <p class="book-author">{{ life.reading.author }}</p>
          </div>
        </div>
        <div class="progress-line">
          <div class="progress-bar"><span style="width: {{ reading_pct }}%;"></span></div>
          <div class="progress-caption">
            <span>{% if life.reading.current_page and life.reading.total_pages %}Page {{ life.reading.current_page }} of {{ life.reading.total_pages }}{% else %}In progress{% endif %}</span>
            <span>{{ reading_pct | round: 1 }}%</span>
          </div>
        </div>
      {% endif %}
    </div>
  </article>


  <article class="tile tile--uses">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="2"></rect><path d="M2 20h20M9 16v4M15 16v4"></path></svg>
          What I use
        </h2>
      </header>
      <ul class="uses-list">
        {% for device in life.uses.devices %}
          <li class="use-item">
            <span class="use-mark" aria-hidden="true"></span>
            <span class="use-text">
              <span class="use-name">{{ device.name }}</span>
              <span class="use-kind">{{ device.kind }}</span>
            </span>
          </li>
        {% endfor %}
      </ul>
    </div>
  </article>

  <article class="tile tile--blog">
    <div class="tile-inner">
      {% assign notes = site.notes | sort: "last_modified_at_timestamp" | reverse %}
      {% assign latest_note = notes | first %}
      <header class="tile-head">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"></path><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"></path></svg>
          Blog
        </h2>
      </header>
      {% if latest_note %}
        <h3 class="blog-title"><a class="blog-link internal-link" href="{{ site.baseurl }}{{ latest_note.url }}">{{ latest_note.title }}</a></h3>
        <p class="blog-date">{{ latest_note.last_modified_at | date: "%b %-d, %Y" }}</p>
        <a class="blog-more internal-link" href="{{ site.baseurl }}/writing">Read more <span aria-hidden="true">&#8599;</span></a>
      {% else %}
        <div class="tile-empty">
          <p>No writing yet. New notes will appear here as soon as they are published.</p>
        </div>
      {% endif %}
    </div>
  </article>

  <article class="tile tile--x{% if life.x.sample %} tile--unconnected{% endif %}">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><path d="M4 4l16 16M20 4L4 20"></path></svg>
          X
        </h2>
        {% unless life.x.sample %}<a class="tile-chip chip-link" href="https://x.com/{{ life.x.handle }}" target="_blank" rel="noopener">@{{ life.x.handle }}</a>{% endunless %}
      </header>
      {% if life.x.sample %}
        <div class="tile-empty">
          <span class="tile-chip chip-soft">Not connected</span>
          <p>Real analytics appear after the local X sync connects.</p>
        </div>
      {% else %}
        <div class="analytics-main">
          <span class="big-number" data-format="number">{{ life.x.impressions }}</span>
          <span class="unit">impressions &middot; {{ life.x.period_days }}d</span>
        </div>
        <div class="spark-chart" role="img" aria-label="Impressions on X posts published per day over the last {{ life.x.period_days }} days">
          {% for day in life.x.daily %}
            {% assign h = day.views | times: 100.0 | divided_by: x_peak | round %}
            <span class="spark-bar{% if day.views == 0 %} is-empty{% endif %}" style="height: {{ h }}%;" tabindex="0" role="img" aria-label="{{ day.date }}: {{ day.views }} impressions" title="{{ day.date }} · {{ day.views }} impressions" data-tooltip="{{ day.date }} · {{ day.views }} impressions"></span>
          {% endfor %}
        </div>
        <p class="tile-foot">{{ life.x.engagement_rate_pct }}% engagement &middot; {{ life.x.posts }} posts</p>
      {% endif %}
    </div>
  </article>

  <article class="tile tile--site{% if life.site.sample %} tile--unconnected{% endif %}">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M3 12h18M12 3c2.5 2.5 3.8 5.6 3.8 9s-1.3 6.5-3.8 9c-2.5-2.5-3.8-5.6-3.8-9S9.5 5.5 12 3Z"></path></svg>
          Site
        </h2>
      </header>
      {% if life.site.sample %}
        <div class="tile-empty">
          <span class="tile-chip chip-soft">Not connected</span>
          <p>Real pageviews appear after GA4 grants the local sync read access.</p>
        </div>
      {% else %}
        <div class="analytics-main">
          <span class="big-number" data-format="number">{{ life.site.pageviews }}</span>
          <span class="unit">pageviews &middot; {{ life.site.period_days }}d</span>
        </div>
        <div class="spark-chart" role="img" aria-label="sambharia.com pageviews per day over the last {{ life.site.period_days }} days">
          {% for day in life.site.daily %}
            {% assign h = day.views | times: 100.0 | divided_by: site_peak | round %}
            <span class="spark-bar{% if day.views == 0 %} is-empty{% endif %}" style="height: {{ h }}%;" tabindex="0" role="img" aria-label="{{ day.date }}: {{ day.views }} pageviews" title="{{ day.date }} · {{ day.views }} pageviews" data-tooltip="{{ day.date }} · {{ day.views }} pageviews"></span>
          {% endfor %}
        </div>
        <p class="tile-foot">{{ life.site.visitors }} visitors{% if life.site.top_page and life.site.top_page.path %} &middot; top {{ life.site.top_page.path }}{% endif %}</p>
      {% endif %}
    </div>
  </article>

  <article class="tile tile--theme" aria-labelledby="theme-card-label">
    <div class="tile-inner">
      <header class="tile-head">
        <h2 class="tile-label" id="theme-card-label">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"></path></svg>
          Theme
        </h2>
      </header>
      <div class="theme-body">
        <p class="theme-state" id="theme-state">Dark</p>
        <button class="theme-toggle" id="theme-toggle" type="button" role="switch" aria-checked="true" aria-label="Switch to light theme">
          <span class="theme-track" aria-hidden="true">
            <svg class="icon icon-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"></circle><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"></path></svg>
            <svg class="icon icon-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"></path></svg>
            <span class="theme-knob"></span>
          </span>
        </button>
      </div>
    </div>
  </article>

</div>
