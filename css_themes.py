from contextlib import contextmanager
from nicegui import ui, app


# Dictionary of pre-configured color palettes for NiceGUI / Quasar
NICEGUI_THEMES = {
    'ocean_dark': {
        'name': 'Ocean Dark',
        'is_dark': True,
        'colors': {
            'primary': '#38bdf8',      # Sky blue (Titles, Names, button bgs)
            'secondary': '#94a3b8',    # Muted slate (Options, descriptions, placeholders)
            'third': '#64748b', # Darker faded slate for inactive secondary
            'accent': '#334155',       # Darker slate border (Borders, placeholders)
            'background': '#0b0f19',   # Deep ocean dark surface
            'dark': '#090d16',
            'positive': '#10b981',
            'negative': '#f43f5e',
            'info': '#0ea5e9',
            'warning': '#f59e0b',
        }
    },
    'emerald_clean': {
        'name': 'Emerald Clean',
        'is_dark': True,
        'colors': {
            'primary': '#10b981',      # Medium emerald (Titles, Names, button bgs)
            'secondary': '#9ca3af',    # Light gray (Options, descriptions, placeholders)
            'third': '#6b7280', # Darker gray for inactive secondary
            'accent': '#064e3b',       # Deep emerald border (Borders, placeholders)
            'background': '#0f172a',   # Deep gray background surface
            'dark': '#111827',
            'positive': '#10b981',
            'negative': '#ef4444',
            'info': '#3b82f6',
            'warning': '#f59e0b',
        }
    },
    'sunset_purple': {
        'name': 'Sunset Purple',
        'is_dark': True,
        'colors': {
            'primary': '#a78bfa',      # Soft vivid violet (Titles, Names, button bgs)
            'secondary': '#fda4af',    # Soft rose pink (Options, descriptions, placeholders)
            'third': '#fda4af88', # Muted/translucent or darker rose pink for inactive
            'accent': '#4c1d95',       # Deep purple border (Borders, placeholders)
            'background': '#09080d',   # Midnight black surface
            'dark': '#0f0e17',
            'positive': '#22c55e',
            'negative': '#e11d48',
            'info': '#38bdf8',
            'warning': '#eab308',
        }
    },
    'corporate_blue': {
        'name': 'Corporate Blue',
        'is_dark': False,
        'colors': {
            'primary': '#1e40af',      # Classic navy blue (Titles, Names, button bgs)
            'secondary': '#475569',    # Slate gray (Options, descriptions, placeholders)
            'third': '#94a3b8', # Lighter slate gray for inactive secondary
            'accent': '#cbd5e1',       # Light gray border (Borders, placeholders)
            'background': '#f8fafc',   # Clean crisp light background
            'dark': '#0f172a',
            'positive': '#16a34a',
            'negative': '#dc2626',
            'info': '#0284c7',
            'warning': '#d97706',
        }
    },
    'dark_corporate_blue': {
        'name': 'Dark Corporate Blue',
        'is_dark': True,
        'colors': {
            'primary': '#3b82f6',      # Bright blue (Titles, Names, button bgs)
            'secondary': '#94a3b8',    # Slate secondary (Options, descriptions, placeholders)
            'third': '#64748b', # Darker slate for inactive secondary
            'accent': '#1e293b',       # Dark border accent (Borders, placeholders)
            'background': '#0b0f19',   # Deep corporate dark background
            'dark': '#0f172a',
            'positive': '#16a34a',
            'negative': '#dc2626',
            'info': '#0284c7',
            'warning': '#d97706',
        }
    },
    'cyberpunk': {
        'name': 'Cyberpunk Neon',
        'is_dark': True,
        'colors': {
            'primary': '#ec4899',      # Neon pink (Titles, Names, button bgs)
            'secondary': '#22d3ee',    # Bright cyan (Options, descriptions, placeholders)
            'third': '#155e75', # Darker dim cyan for inactive secondary
            'accent': '#581c87',       # Deep electric border (Borders, placeholders)
            'background': '#02040a',   # Pure black void surface
            'dark': '#030712',
            'positive': '#10b981',
            'negative': '#f43f5e',
            'info': '#06b6d4',
            'warning': '#facc15',
        }
    },
    'minimal_latte': {
        'name': 'Minimal Latte',
        'is_dark': False,
        'colors': {
            'primary': '#78350f',      # Warm espresso brown (Titles, Names, button bgs)
            'secondary': '#92400e',    # Rich warm brown (Options, descriptions, placeholders)
            'third': '#d97706', # Lighter warm brown/amber for inactive secondary
            'accent': '#e7e5e4',       # Warm stone border (Borders, placeholders)
            'background': '#fafaf9',   # Soft warm cream background
            'dark': '#1c1917',
            'positive': '#16a34a',
            'negative': '#dc2626',
            'info': '#0284c7',
            'warning': '#d97706',
        }
    },
    'solar_amber': {
        'name': 'Solar Amber',
        'is_dark': False,
        'colors': {
            'primary': '#b45309',      # Amber orange (Titles, Names, button bgs)
            'secondary': '#78350f',    # Dark amber/brown (Options, descriptions, placeholders)
            'third': '#b45309', # Lighter amber variant for inactive secondary
            'accent': '#fde68a',       # Soft yellow border (Borders, placeholders)
            'background': '#fffbeb',   # Warm sunlit light background
            'dark': '#1f2937',
            'positive': '#16a34a',
            'negative': '#dc2626',
            'info': '#0284c7',
            'warning': '#d97706',
        }
    },
    'pink_blush': {
        'name': 'Pink Blush',
        'is_dark': False,
        'colors': {
            'primary': '#be185d',      # Deep rose pink (Titles, Names, button bgs)
            'secondary': '#831843',    # Dark berry/magenta (Options, descriptions, placeholders)
            'third': '#be185d',        # Lighter pink variant for inactive secondary
            'accent': '#fbcfe8',       # Soft pink border (Borders, placeholders)
            'background': '#fff1f2',   # Warm rosy light background
            'dark': '#1f2937',
            'positive': '#10b981',
            'negative': '#f43f5e',
            'info': '#0ea5e9',
            'warning': '#f59e0b',
        }
    },
    'neon_orchid': {
        'name': 'Neon Orchid',
        'is_dark': True,
        'colors': {
            'primary': '#f472b6',      # Bright orchid pink (Titles, Names, button bgs)
            'secondary': '#f9a8d4',    # Soft pink (Options, descriptions, placeholders)
            'third': '#f472b6',        # Variant for inactive secondary
            'accent': '#831843',       # Deep magenta border (Borders, placeholders)
            'background': '#18181b',   # Sleek dark background
            'dark': '#1f2937',
            'positive': '#10b981',
            'negative': '#f43f5e',
            'info': '#0ea5e9',
            'warning': '#f59e0b',
        }
    }
}

def apply_theme(theme_key: str):
    """Applies a theme from the dictionary to NiceGUI at runtime."""
    if theme_key not in NICEGUI_THEMES:
        print(f"Theme '{theme_key}' not found.")
        return

    theme = NICEGUI_THEMES[theme_key]
    colors = theme['colors']

    # 1. Apply primary/secondary brand colors to Quasar UI elements
    ui.colors(
        primary=colors['primary'],
        secondary=colors['secondary'],
        third=colors['third'],
        bg=colors['background'],
        accent=colors['accent'],
        dark=colors['dark'],
        positive=colors['positive'],
        negative=colors['negative'],
        info=colors['info'],
        warning=colors['warning'],
    )

    # 2. Toggle dark/light mode
    dark_mode = ui.dark_mode()
    if theme['is_dark']:
        dark_mode.enable()
    else:
        dark_mode.disable()

@contextmanager
def frame(title: str, theme_key: str = 'ocean_dark'):
    """A layout frame that handles theme application, page title, header, and drawer sidebar."""
    app.storage.user.setdefault('theme_key', 'ocean_dark')
    active_theme = app.storage.user['theme_key'] or theme_key 
    
    apply_theme(active_theme)
    ui.page_title(title)

    with ui.column().classes('w-full p-6'):
        yield