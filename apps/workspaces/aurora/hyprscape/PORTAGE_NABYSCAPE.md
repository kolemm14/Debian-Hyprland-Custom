# Portage NabyScape → HyprScape

HyprScape uses the actual C# source under `nabyscape/src/NabyScape` as a behavior reference, not as a runtime dependency. Its UI is migrating from GTK to Quickshell/QML. Linux system integrations remain explicit adapters such as MPRIS/playerctl, PipeWire/wpctl, `/proc`, and XDG files. The legacy GTK implementation remains in `hyprscape.py` during the staged port.

## Références sources et équivalents Linux

| Comportement NabyScape | Source examinée | Adaptation HyprScape | État |
| --- | --- | --- | --- |
| Valeurs du preset Daily Notch | `docs/presets/default-layout.json` | `DEFAULT_CONFIG` and `config.example.json`: 327×36 closed, 447×207 hover, 526 px panel, padding 32, hover 180/550 ms | Porté |
| Modèles et bornes des réglages | `Application/Models.cs` | `normalize_config()` validates/clamps local XDG JSON; GTK settings update the live window | Partiel : current Linux settings expose shape, geometry, hover and idle timeout |
| Fenêtre flottante et états glance/peek/expanded | `UI/Island/OverlayWindow.cs`, `UI/Island/CompactOverlay.cs` | Quickshell `PanelWindow` top layer with compact, preview and expanded states | Portage QML initial en cours |
| Contour, position et transitions | `Motion/IslandGeometry.cs`, `Motion/Motion.cs` | Qt Quick sizing and transitions | Adapté ; Windows animation framework not copied |
| Aperçus au survol | `UI/Island/PeekCarousel.cs`, `UI/Island/HoverPagePolicy.cs`, `UI/Island/PeekInteractionPolicy.cs` | Quickshell compact/preview transition and a first media preview | Partiel : the GTK reference has more pages and touch/drag/detach behavior |
| Navigation horizontale du panneau | `UI/Island/PanelNavigation.cs` | Quickshell `StackLayout` with Media, Focus, System and Tasks pages | Partiel : keyboard and gesture navigation remain |
| Fermeture après inactivité | `UI/Island/AutoCloseOverlay.cs` | Configurable expanded-state timeout; pointer/key/button activity resets it | Partiel : menus/editors are not all excluded as in NabyScape |
| Réglages et aperçu | `UI/Settings/SettingsWindow.cs`, `SettingsCategories.cs`, `SettingsControls.cs`, `SettingsBounds.cs`, `SettingsInteractionFeatures.cs`, `SettingsCustomization.cs` | Existing XDG JSON dimensions and hover delays are read by QML | Portage partiel : GTK settings are not yet available in QML |
| Lecteur média et sortie audio | `Features/Media/` | Quickshell media panel calls `playerctl`; volume output controls remain in the GTK reference | Partiel : PipeWire/wpctl actions still need QML port |
| Météo et système | `Features/Weather/WeatherService.cs`, `Features/System/SystemMonitor.cs` | QML system page currently shows local time; weather and resource readings remain in GTK | À porter |

## Limites de compatibilité

Windows APIs such as WPF, HWND, Windows display enumeration, Windows startup integration, and Windows-specific media/session controls are not called from HyprScape. Their Linux counterparts must remain explicit adapters; an unavailable capability must not be represented as a working feature. The current hover deck intentionally implements six useful Linux pages, not all seventeen entries in the NabyScape Windows preset.

## Validation de cette adaptation

The source-level port was checked against `default-layout.json`, `Models.cs`, the island state/geometry code, hover page policy/carousel, auto-close policy, and settings implementation. The storage service imports the existing `tasks.json` shape once without deleting the source; subsequent task CRUD uses SQLite. Runtime and configuration checks are recorded in the project handoff when run.
