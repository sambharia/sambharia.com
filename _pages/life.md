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
{% assign steps_peak = life.fitness.week_peaks.steps | default: 1 %}
{% if steps_peak == 0 %}{% assign steps_peak = 1 %}{% endif %}
{% assign energy_peak = life.fitness.week_peaks.active_energy_kcal | default: 1 %}
{% if energy_peak == 0 %}{% assign energy_peak = 1 %}{% endif %}
{% assign distance_peak = life.fitness.week_peaks.distance_km | default: 1 %}
{% if distance_peak == 0 %}{% assign distance_peak = 1 %}{% endif %}
{% assign lifting_peak = life.lifting.week | map: "value" | sort | last %}
{% if lifting_peak == nil or lifting_peak == 0 %}{% assign lifting_peak = 1 %}{% endif %}
{% assign x_peak = life.x.daily | map: "views" | sort | last %}
{% if x_peak == nil or x_peak == 0 %}{% assign x_peak = 1 %}{% endif %}
{% assign site_peak = life.site.daily | map: "views" | sort | last %}
{% if site_peak == nil or site_peak == 0 %}{% assign site_peak = 1 %}{% endif %}
{% assign featured_photo = site.data.photos | where: "featured", true | first %}
{% if featured_photo == nil %}{% assign featured_photo = site.data.photos | first %}{% endif %}

<div class="life-head">
  <div class="life-head-bar">
    <span class="life-updated">
      <span class="life-pulse" aria-hidden="true"></span>
      Snapshot &middot; {{ site.time | date: "%b %-d, %Y" }}
    </span>
  </div>
  <h1 class="life-title">Life, lately.</h1>
</div>

<div class="bento" id="life-grid">

  <article class="tile tile--fitness{% if life.fitness.sample %} tile--unconnected{% endif %}">
    <header class="tile-head">
      <h2 class="tile-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 16c0-1.1.9-2 2-2h1.5a2 2 0 0 1 2 2v2a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-2ZM14.5 8c0-1.1.9-2 2-2H18a2 2 0 0 1 2 2v2a2 2 0 0 1-2 2h-1.5a2 2 0 0 1-2-2V8Z"></path><path d="M6.5 14V9.5M12 11v3M17.5 16v-4.5"></path></svg>
        Fitness
      </h2>
      <span class="tile-chip chip-soft">Daily activity</span>
    </header>
    {% if life.fitness.sample %}
      <div class="tile-empty">
        <span class="tile-chip chip-soft">Not connected</span>
        <h3>Waiting for your iPhone</h3>
        <p>Rounded daily Fitness totals will appear here after the Health Shortcut is connected.</p>
      </div>
    {% else %}
      <div class="fitness-overview">
        <div class="fitness-rings" role="img" aria-label="Fitness goals for {{ life.fitness.today_date | date: '%B %-d, %Y' }}. Steps: {{ life.fitness.today | default: 'Not available' }} of {{ life.fitness.goals.steps }} steps. Active Energy: {{ life.fitness.today_active_energy_kcal | default: 'Not available' }} of {{ life.fitness.goals.active_energy_kcal }} kilocalories. Walking/Running Distance: {{ life.fitness.today_distance_km | default: 'Not available' }} of {{ life.fitness.goals.distance_km }} kilometres.">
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
          <span class="fitness-rings-caption" aria-hidden="true">{% if life.fitness.today_date == fitness_today %}Today{% else %}Latest{% endif %}</span>
        </div>
        <ul class="fitness-goals">
          <li class="fitness-goal fitness-goal--steps">
            <span class="fitness-goal-name">Steps</span>
            <p class="fitness-goal-value">{% if life.fitness.today == nil %}<span>Not available</span>{% else %}<strong data-format="number">{{ life.fitness.today }}</strong><span>steps</span>{% endif %}</p>
            <span class="fitness-goal-target">Goal <span data-format="number">{{ life.fitness.goals.steps }}</span> steps</span>
          </li>
          <li class="fitness-goal fitness-goal--active-energy">
            <span class="fitness-goal-name">Active Energy</span>
            <p class="fitness-goal-value">{% if life.fitness.today_active_energy_kcal == nil %}<span>Not available</span>{% else %}<strong data-format="number">{{ life.fitness.today_active_energy_kcal }}</strong><span>kcal</span>{% endif %}</p>
            <span class="fitness-goal-target">Goal <span data-format="number">{{ life.fitness.goals.active_energy_kcal }}</span> kcal</span>
          </li>
          <li class="fitness-goal fitness-goal--distance">
            <span class="fitness-goal-name">Distance</span>
            <p class="fitness-goal-value">{% if life.fitness.today_distance_km == nil %}<span>Not available</span>{% else %}<strong>{{ life.fitness.today_distance_km }}</strong><span>km</span>{% endif %}</p>
            <span class="fitness-goal-target">Walking/Running Distance &middot; Goal {{ life.fitness.goals.distance_km }} km</span>
          </li>
        </ul>
      </div>
      <div class="fitness-week-head">
        <p class="mini-label">This week</p>
        <ul class="fitness-week-legend" aria-label="Weekly bar colours">
          <li class="fitness-key--steps">Steps</li>
          {% if life.fitness.active_energy_history != empty %}<li class="fitness-key--active-energy">Active Energy</li>{% endif %}
          {% if life.fitness.distance_history != empty %}<li class="fitness-key--distance">Distance</li>{% endif %}
        </ul>
      </div>
      <div class="bar-chart bar-chart--fitness" role="img" aria-label="Weekly Steps, Active Energy, and Walking/Running Distance. Each metric is scaled to its own weekly maximum; hover or focus a bar for its value and date.">
        {% for day in life.fitness.week %}
          {% assign steps_h = day.value | default: 0 | times: 100.0 | divided_by: steps_peak | round %}
          {% assign energy_h = day.active_energy_kcal | default: 0 | times: 100.0 | divided_by: energy_peak | round %}
          {% assign distance_h = day.distance_km | default: 0 | times: 100.0 | divided_by: distance_peak | round %}
          <div class="bar-col{% if forloop.index0 == life.fitness.today_index %} is-today{% endif %}">
            <div class="bar-track fitness-bar-group">
              {% if day.value == nil %}
                <span class="fitness-bar fitness-bar--steps is-unavailable" style="height: 0%;" tabindex="0" role="img" aria-label="{{ day.date }}: Steps unavailable" title="{{ day.date }} · Steps unavailable" data-tooltip="{{ day.date }} · Steps unavailable"></span>
              {% else %}
                <span class="fitness-bar fitness-bar--steps{% if day.value == 0 %} is-empty{% endif %}" style="height: {{ steps_h }}%;" tabindex="0" role="img" aria-label="{{ day.date }}: {{ day.value }} steps" title="{{ day.date }} · {{ day.value }} steps" data-tooltip="{{ day.date }} · {{ day.value }} steps"></span>
              {% endif %}
              {% if day.active_energy_kcal != nil %}<span class="fitness-bar fitness-bar--active-energy{% if day.active_energy_kcal == 0 %} is-empty{% endif %}" style="height: {{ energy_h }}%;" tabindex="0" role="img" aria-label="{{ day.date }}: {{ day.active_energy_kcal }} kilocalories Active Energy" title="{{ day.date }} · {{ day.active_energy_kcal }} kcal Active Energy" data-tooltip="{{ day.date }} · {{ day.active_energy_kcal }} kcal Active Energy"></span>{% endif %}
              {% if day.distance_km != nil %}<span class="fitness-bar fitness-bar--distance{% if day.distance_km == 0 %} is-empty{% endif %}" style="height: {{ distance_h }}%;" tabindex="0" role="img" aria-label="{{ day.date }}: {{ day.distance_km }} kilometres Walking/Running Distance" title="{{ day.date }} · {{ day.distance_km }} km Walking/Running Distance" data-tooltip="{{ day.date }} · {{ day.distance_km }} km Walking/Running Distance"></span>{% endif %}
            </div>
            <span class="bar-label" aria-hidden="true">{{ day.day }}</span>
          </div>
        {% endfor %}
      </div>
      <div class="tile-foot fitness-foot">
        <span><strong>{{ life.fitness.streak_days }}</strong>-day Steps streak</span>
        <span>{{ life.fitness.today_date | date: "%b %-d" }} latest totals</span>
        <span class="fitness-chart-note">Weekly bars use a separate scale for each metric</span>
      </div>
    {% endif %}
  </article>

  <article class="tile tile--music{% if life.music.sample %} tile--unconnected{% endif %}" id="music-card" style="--art-a: {{ life.music.art_from | default: '#ff9966' }}; --art-b: {{ life.music.art_to | default: '#5b3df5' }};">
    <header class="tile-head">
      <h2 class="tile-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 18V5l10-2v13"></path><circle cx="6" cy="18" r="3"></circle><circle cx="16" cy="16" r="3"></circle></svg>
        Listening
      </h2>
      <a class="music-status music-source-link" id="music-status" href="{{ life.music.channel_url | default: 'https://music.youtube.com' }}" target="_blank" rel="noopener">
        <svg class="music-status-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m17 2 4 4-4 4M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4M21 13v1a4 4 0 0 1-4 4H3"></path></svg>
        <span id="music-status-text">Songs on repeat · YouTube Music</span>
      </a>
    </header>
    {% if life.music.sample %}
      <div class="tile-empty">
        <span class="tile-chip chip-soft">Not connected</span>
        <h3>Public Listening not connected</h3>
        <p>Songs on repeat will appear here when the public YouTube Music profile is configured.</p>
      </div>
    {% else %}
    <div class="music-main">
      <div class="album-art">
        <div class="vinyl" aria-hidden="true"><span class="vinyl-label"></span></div>
        <button class="album-sleeve music-play{% unless life.music.art_url and life.music.art_url != '' %} album-sleeve--empty{% endunless %}" type="button" data-video-id="{{ life.music.video_id }}" aria-label="Play preview of {{ life.music.title | escape }}" aria-pressed="false" title="Play / pause preview">
          {% if life.music.art_url and life.music.art_url != '' %}<img class="album-cover" src="{{ life.music.art_url }}" alt="Album artwork for {{ life.music.title | escape }}" loading="lazy">{% else %}<span class="album-glyph" aria-hidden="true">&#9835;</span>{% endif %}
          <span class="music-play-icon" aria-hidden="true"><svg class="icon-play" viewBox="0 0 24 24"><path d="m8 5 11 7-11 7Z"></path></svg><svg class="icon-pause" viewBox="0 0 24 24"><path d="M7 5h4v14H7zM14 5h4v14h-4z"></path></svg></span>
        </button>
      </div>
      <div class="music-info">
        <h3 class="music-title" id="music-title"><a class="music-title-link" href="{{ life.music.url }}" target="_blank" rel="noopener">{{ life.music.title }}</a></h3>
        <p class="music-artist" id="music-artist">{% if life.music.artist_url %}<a class="music-part-link" href="{{ life.music.artist_url }}" target="_blank" rel="noopener">{{ life.music.artist }}</a>{% else %}{{ life.music.artist }}{% endif %}{% if life.music.album %} <span>&middot;</span> {% if life.music.album_url %}<a class="music-part-link" href="{{ life.music.album_url }}" target="_blank" rel="noopener">{{ life.music.album }}</a>{% else %}{{ life.music.album }}{% endif %}{% endif %}</p>
        <p class="music-meta">
          {% if life.music.duration %}<span>{{ life.music.duration }}</span>{% endif %}
          <span>30-sec preview · no autoplay</span>
        </p>
        <a class="music-link" id="music-link" href="{{ life.music.url }}" target="_blank" rel="noopener">Open full track <span aria-hidden="true">&#8599;</span></a>
      </div>
    </div>
    <div class="recent">
      <p class="mini-label">On repeat</p>
      <ol class="recent-list" id="recent-list">
        {% for track in life.music.recent %}
          <li>
            <a class="recent-track-link" href="{{ track.url | default: life.music.channel_url }}" target="_blank" rel="noopener"{% if track.url %} title="Open {{ track.title | escape }} on YouTube Music"{% endif %}>
              <span class="recent-title">{{ track.title }}</span>
              <span class="recent-artist">{{ track.artist }}</span>
              <span class="recent-time">{{ track.duration }}</span>
            </a>
          </li>
        {% endfor %}
      </ol>
    </div>
    {% endif %}
  </article>

  <article class="tile tile--lifting{% if life.lifting.sample %} tile--unconnected{% endif %}">
    <header class="tile-head">
      <h2 class="tile-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6.5 6.5v11M3.5 9v5M17.5 6.5v11M20.5 9v5M6.5 12h11"></path><path d="M1.5 10.5v2M22.5 10.5v2"></path></svg>
        Lifting
      </h2>
      <span class="tile-chip chip-soft">{% if life.lifting.sample %}Not connected{% else %}{% if life.lifting.volume_delta_pct > 0 %}+{% endif %}{{ life.lifting.volume_delta_pct }}% vs last week{% endif %}</span>
    </header>
    {% if life.lifting.sample %}
      <div class="tile-empty">
        <span class="tile-chip chip-soft">Not connected</span>
        <h3>Hevy not connected</h3>
        <p>Weekly workouts will appear after the local Hevy sync is configured.</p>
      </div>
    {% else %}
    <div class="lifting-main">
      <div>
        <span class="big-number" data-format="number">{{ life.lifting.volume_week_kg }}</span><span class="unit">kg</span>
        <p class="tile-sub">lifted this week</p>
      </div>
      <div class="sessions" aria-label="{{ life.lifting.sessions_week }} of {{ life.lifting.sessions_target }} sessions">
        <div class="session-dots" aria-hidden="true">
          {% for i in (1..life.lifting.sessions_target) %}
            <span class="session-dot{% if i <= life.lifting.sessions_week %} is-filled{% endif %}"></span>
          {% endfor %}
        </div>
        <span class="session-caption">{{ life.lifting.sessions_week }}/{{ life.lifting.sessions_target }} sessions</span>
      </div>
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
    <div class="tile-foot lifting-foot">
      <span><strong>{{ life.lifting.last_workout.name }}</strong> &middot; {{ life.lifting.last_workout.date }} &middot; {{ life.lifting.last_workout.duration_min }} min</span>
      <span class="pr-badge">PR {{ life.lifting.personal_best.exercise }} {{ life.lifting.personal_best.weight_kg }}kg &times; {{ life.lifting.personal_best.reps }}</span>
    </div>
    {% endif %}
  </article>

  <article class="tile tile--reading{% if life.reading.sample %} tile--unconnected{% endif %}">
    <header class="tile-head">
      <h2 class="tile-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z"></path></svg>
        Reading
      </h2>
      <span class="tile-chip chip-soft">
        {% if life.reading.books_finished_year and life.reading.books_finished_year > 0 %}
          {{ life.reading.books_finished_year }} finished this year
        {% else %}
          Apple Books
        {% endif %}
      </span>
    </header>
    {% if life.reading.sample %}
      <div class="tile-empty">
        <span class="tile-chip chip-soft">Not connected</span>
        <h3>Apple Books not connected</h3>
        <p>Current Reading progress will appear after the local Apple Books sync is configured.</p>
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
    <div class="tile-foot">
      {% if life.reading.last_opened %}Last opened <strong>{{ life.reading.last_opened | date: "%b %-d" }}</strong>{% else %}Synced from Apple Books{% endif %}
    </div>
    {% endif %}
  </article>

  <article class="tile tile--theme" aria-labelledby="theme-card-label">
    <header class="tile-head">
      <h2 class="tile-label" id="theme-card-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"></circle><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"></path></svg>
        Theme
      </h2>
    </header>
    <div class="theme-body">
      <div class="theme-copy">
        <p class="theme-state" id="theme-state">Dark</p>
        <p class="theme-hint">Saved on this device</p>
      </div>
      <button class="theme-toggle" id="theme-toggle" type="button" role="switch" aria-checked="true" aria-label="Switch to light theme">
        <span class="theme-track" aria-hidden="true">
          <svg class="icon icon-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <circle cx="12" cy="12" r="4"></circle>
            <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"></path>
          </svg>
          <svg class="icon icon-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"></path>
          </svg>
          <span class="theme-knob"></span>
        </span>
      </button>
    </div>
  </article>

  <article class="tile tile--shipping{% if life.contributions.sample %} tile--unconnected{% endif %}">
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
        <h3>Public contributions not connected</h3>
        <p>Public GitHub activity will appear after the contribution sync succeeds.</p>
      </div>
    {% else %}
    <div class="shipping-main">
      <span class="big-number big-number--md" data-shipping="events" data-format="number">{{ life.shipping.events_this_week }}</span>
      <span class="unit">public events this week</span>
    </div>
    <div class="contribution-wrap">
      <div class="contribution-graph" id="contribution-graph" role="img" aria-label="GitHub contributions over the last year"></div>
      <div class="contribution-caption"><span>last year</span><span id="contribution-total"></span></div>
    </div>
    <div class="shipping-latest">
      <div class="shipping-latest-head">
        <span class="mini-label">Latest</span>
        <span class="shipping-repo" data-shipping="repo">{{ life.shipping.latest_repo }}</span>
        <span class="shipping-repos" data-shipping="repos">{{ life.shipping.repos_touched }} repos</span>
      </div>
      <p class="shipping-msg" data-shipping="message">{{ life.shipping.latest_message }}</p>
    </div>
    {% endif %}
  </article>

  <article class="tile tile--x{% if life.x.sample %} tile--unconnected{% endif %}">
    <header class="tile-head">
      <h2 class="tile-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><path d="M4 4l16 16M20 4L4 20"></path></svg>
        X
      </h2>
      {% if life.x.sample %}<span class="tile-chip chip-soft">Not connected</span>{% else %}<a class="tile-chip chip-link" href="https://x.com/{{ life.x.handle }}" target="_blank" rel="noopener">@{{ life.x.handle }}</a>{% endif %}
    </header>
    {% if life.x.sample %}
      <div class="tile-empty">
        <span class="tile-chip chip-soft">Not connected</span>
        <h3>X analytics not connected</h3>
        <p>Real analytics will appear after the local X sync is configured.</p>
      </div>
    {% else %}
    <div class="analytics-main">
      <span class="big-number big-number--md" data-format="number">{{ life.x.impressions }}</span>
      <span class="unit">impressions &middot; {{ life.x.period_days }}d</span>
      <span class="tile-chip analytics-delta {% if life.x.impressions_delta_pct >= 0 %}chip-up{% else %}chip-soft{% endif %}">
        {% if life.x.impressions_delta_pct > 0 %}+{% endif %}{{ life.x.impressions_delta_pct }}% vs prev
      </span>
    </div>
    <div class="spark-chart" role="img" aria-label="Impressions on X posts published per day over the last {{ life.x.period_days }} days">
      {% for day in life.x.daily %}
        {% assign h = day.views | times: 100.0 | divided_by: x_peak | round %}
        <span class="spark-bar{% if day.views == 0 %} is-empty{% endif %}" style="height: {{ h }}%;" tabindex="0" role="img" aria-label="{{ day.date }}: {{ day.views }} impressions" title="{{ day.date }} · {{ day.views }} impressions" data-tooltip="{{ day.date }} · {{ day.views }} impressions"></span>
      {% endfor %}
    </div>
    <div class="analytics-stats">
      <span><strong data-format="number">{{ life.x.engagements }}</strong> engagements</span>
      <span><strong>{{ life.x.engagement_rate_pct }}%</strong> rate</span>
      <span><strong data-format="number">{{ life.x.posts }}</strong> posts</span>
    </div>
    {% if life.x.top_post and life.x.top_post.text and life.x.top_post.text != '' %}
    <div class="tile-foot analytics-top">
      <span class="mini-label">Top post</span>
      <span class="analytics-top-text">{{ life.x.top_post.text }}</span>
      <span class="analytics-top-metric">{{ life.x.top_post.impressions }} impr.</span>
    </div>
    {% endif %}
    {% endif %}
  </article>

  <article class="tile tile--site{% if life.site.sample %} tile--unconnected{% endif %}">
    <header class="tile-head">
      <h2 class="tile-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M3 12h18M12 3c2.5 2.5 3.8 5.6 3.8 9s-1.3 6.5-3.8 9c-2.5-2.5-3.8-5.6-3.8-9S9.5 5.5 12 3Z"></path></svg>
        Site
      </h2>
      {% if life.site.sample %}
        <span class="tile-chip chip-soft">Not connected</span>
      {% else %}
        <a class="tile-chip chip-link" href="https://sambharia.com" target="_blank" rel="noopener">{{ life.site.site }}</a>
      {% endif %}
    </header>
    {% if life.site.sample %}
      <div class="tile-empty">
        <span class="empty-mark" aria-hidden="true">↗</span>
        <h3>Analytics not connected</h3>
        <p>Real pageviews will appear after Google Analytics grants the local sync read-only access.</p>
      </div>
    {% else %}
      <div class="analytics-main">
        <span class="big-number big-number--md" data-format="number">{{ life.site.pageviews }}</span>
        <span class="unit">pageviews &middot; {{ life.site.period_days }}d</span>
        <span class="tile-chip analytics-delta {% if life.site.pageviews_delta_pct >= 0 %}chip-up{% else %}chip-soft{% endif %}">
          {% if life.site.pageviews_delta_pct > 0 %}+{% endif %}{{ life.site.pageviews_delta_pct }}% vs prev
        </span>
      </div>
      <div class="spark-chart" role="img" aria-label="sambharia.com pageviews per day over the last {{ life.site.period_days }} days">
        {% for day in life.site.daily %}
          {% assign h = day.views | times: 100.0 | divided_by: site_peak | round %}
          <span class="spark-bar{% if day.views == 0 %} is-empty{% endif %}" style="height: {{ h }}%;" tabindex="0" role="img" aria-label="{{ day.date }}: {{ day.views }} pageviews" title="{{ day.date }} · {{ day.views }} pageviews" data-tooltip="{{ day.date }} · {{ day.views }} pageviews"></span>
        {% endfor %}
      </div>
      <div class="analytics-stats">
        <span><strong data-format="number">{{ life.site.visitors }}</strong> visitors</span>
        <span><strong>{% if life.site.visitors_delta_pct > 0 %}+{% endif %}{{ life.site.visitors_delta_pct }}%</strong> visitors vs prev</span>
      </div>
      {% if life.site.top_page and life.site.top_page.path %}
      <div class="tile-foot analytics-top">
        <span class="mini-label">Top page</span>
        <span class="analytics-top-text">{{ life.site.top_page.path }}</span>
        <span class="analytics-top-metric">{{ life.site.top_page.views }} views</span>
      </div>
      {% endif %}
    {% endif %}
  </article>

  <article class="tile tile--location" aria-labelledby="location-card-label">
    <header class="tile-head">
      <h2 class="tile-label" id="location-card-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"></path><circle cx="12" cy="10" r="2.5"></circle></svg>
        Location
      </h2>
      <span class="tile-chip chip-soft">City level</span>
    </header>
    <div class="location-body">
      <div class="location-map">
        <img src="{{ life.location.map | relative_url }}" alt="{{ life.location.map_alt | escape }}" loading="lazy" width="420" height="320">
        <p class="location-city">{{ life.location.display }}</p>
        <a class="location-attribution" href="{{ life.location.attribution_url }}" target="_blank" rel="noopener">{{ life.location.attribution }}</a>
      </div>
      <div class="location-travel">
        <h3 class="mini-label">Visited &middot; {{ visited_count }} countries</h3>
        <ul class="location-visited">
          {% for country in life.location.visited %}
            <li>{{ country.name }}</li>
          {% endfor %}
        </ul>
      </div>
    </div>
  </article>

  <article class="tile tile--weather{% if life.weather.sample %} tile--unconnected{% endif %}" aria-labelledby="weather-card-label">
    <header class="tile-head">
      <h2 class="tile-label" id="weather-card-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17.5 19H7a5 5 0 1 1 1.7-9.7A6 6 0 0 1 20 12.5 3.3 3.3 0 0 1 17.5 19Z"></path></svg>
        Weather
      </h2>
      {% if life.weather.sample %}
        <span class="tile-chip chip-soft">Not connected</span>
      {% else %}
        <a class="tile-chip chip-link" href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo</a>
      {% endif %}
    </header>
    <p class="weather-city">{{ life.location.display }}</p>
    {% if life.weather.sample %}
      <div class="tile-empty weather-empty">
        <span class="empty-mark" aria-hidden="true">&#9729;</span>
        <h3>Weather not connected</h3>
        <p>Current city-level conditions will appear after the local sync is configured.</p>
      </div>
    {% else %}
      <div class="weather-main">
        <div class="weather-reading">
          <span class="big-number big-number--xl">{{ life.weather.temperature_c }}&deg;</span><span class="weather-unit">C</span>
          <p class="weather-condition">{{ life.weather.condition }}</p>
          <p class="weather-feels">Feels like {{ life.weather.feels_like_c }}&deg;C</p>
        </div>
        <div class="weather-symbol" role="img" aria-label="{% if life.weather.is_day %}Daytime{% else %}Nighttime{% endif %}: {{ life.weather.condition | escape }}">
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
        </div>
      </div>
      <dl class="weather-details">
        <div><dt>Humidity</dt><dd>{{ life.weather.humidity_pct }}%</dd></div>
        <div><dt>Wind</dt><dd>{{ life.weather.wind_kph }} km/h</dd></div>
        <div><dt>Rain</dt><dd>{{ life.weather.precipitation_mm }} mm</dd></div>
      </dl>
      <p class="weather-updated">Updated <time datetime="{{ life.weather.updated_at }}">{{ life.weather.updated_at | date: "%b %-d, %H:%M" }}</time></p>
    {% endif %}
  </article>

  <article class="tile tile--uses">
    <header class="tile-head">
      <h2 class="tile-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="2"></rect><path d="M2 20h20M9 16v4M15 16v4"></path></svg>
        What I use
      </h2>
      <span class="tile-chip chip-soft">Hardware</span>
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
  </article>

  <article class="tile tile--socials">
    <header class="tile-head">
      <h2 class="tile-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"></circle><path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8"></path></svg>
        Socials
      </h2>
      <span class="tile-chip chip-soft">Say hi</span>
    </header>
    <ul class="social-list">
      {% for link in life.socials.links %}
        <li>
          <a class="social-link" href="{{ link.url }}"{% unless link.url contains "mailto:" %} target="_blank"{% endunless %} rel="noopener" aria-label="{{ link.label }} — {{ link.handle }}">
            <span class="social-label">{{ link.label }}</span>
            <span class="social-handle">{{ link.handle }}</span>
          </a>
        </li>
      {% endfor %}
    </ul>
  </article>

  <article class="tile tile--blog">
    {% assign notes = site.notes | sort: "last_modified_at_timestamp" | reverse %}
    {% assign latest_note = notes | first %}
    <header class="tile-head">
      <h2 class="tile-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"></path><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"></path></svg>
        Blog
      </h2>
      <a class="tile-chip chip-link internal-link" href="{{ site.baseurl }}/writing">All writing</a>
    </header>
    {% if latest_note %}
      <p class="blog-date">{{ latest_note.last_modified_at | date: "%b %-d, %Y" }}</p>
      <h3 class="blog-title"><a class="blog-link internal-link" href="{{ site.baseurl }}{{ latest_note.url }}">{{ latest_note.title }}</a></h3>
      <p class="blog-meta">Latest writing</p>
    {% else %}
      <div class="tile-empty">
        <span class="empty-mark" aria-hidden="true">&#9998;</span>
        <h3>No writing yet</h3>
        <p>New notes will appear here as soon as they are published.</p>
      </div>
    {% endif %}
  </article>

  <article class="tile tile--photos">
    <header class="tile-head">
      <h2 class="tile-label">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h3l1.5-2h7L17 7h3a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2Z"></path><circle cx="12" cy="13" r="3.5"></circle></svg>
        Photos
      </h2>
      <a class="tile-chip chip-link" href="{{ '/photos/' | relative_url }}">{{ site.data.photos | size }} photos</a>
    </header>
    {% if featured_photo %}
    <a class="photos-feature" href="{{ '/photos/' | relative_url }}" aria-label="View the photos gallery: {{ featured_photo.caption | escape }}">
      <span class="photos-feature-media">
        <img src="{{ featured_photo.src | relative_url }}" alt="{{ featured_photo.alt | escape }}" loading="lazy" decoding="async">
      </span>
      <span class="photos-feature-copy">
        <span class="photos-feature-kicker">Selected frame</span>
        <span class="photos-feature-caption">{{ featured_photo.caption }}</span>
        <span class="photos-feature-desc">{{ featured_photo.alt }}</span>
        <span class="photos-feature-link">Browse the gallery <span aria-hidden="true">&#8599;</span></span>
      </span>
    </a>
    {% endif %}
  </article>

</div>
