"""One QSS template for both themes. $tokens are substituted by renderer.py.

Rules live in docs/design.md. Never hardcode a color here — only $tokens.
"""

QSS_TEMPLATE = """
/* ============ Base ============ */
* { font-family: "$font_family"; font-size: $font_body; }
QMainWindow, QDialog { background-color: $bg_base; }
QWidget { background-color: $bg_base; color: $text_primary; }
QLabel { background-color: transparent; }

/* ============ Menu bar & menus ============ */
QMenuBar { background-color: $bg_base; border-bottom: 1px solid $border; padding: 1px; }
QMenuBar::item { padding: 4px 10px; background: transparent; border-radius: $radius; }
QMenuBar::item:selected { background-color: $bg_hover; }
QMenu { background-color: $bg_surface; border: 1px solid $border; padding: 4px 0; }
QMenu::item { padding: 5px $space_xl 5px $menu_item_pad_left; }
QMenu::icon { padding-left: 0; left: $menu_icon_left; }
QMenu::indicator { width: 14px; height: 14px; left: $space_sm; }
QMenu::icon:checked { background-color: $accent_subtle; border: 1px solid $accent;
                      border-radius: $radius; }
QMenu::item:selected { background-color: $accent_subtle; }
QMenu::item:disabled { color: $text_disabled; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }

/* ============ Toolbar ============ */
QToolBar { background-color: $bg_base; border-bottom: 1px solid $border;
           min-height: $toolbar_height; spacing: $space_xs; padding: 2px $space_sm; }
QToolBar::separator { width: 1px; background: $border; margin: 6px $space_sm; }
QToolButton { background: transparent; border: none; border-radius: $radius;
              padding: 4px $space_sm; color: $text_secondary; }
QToolButton:hover { background-color: $bg_hover; }
QToolButton:pressed { background-color: $bg_pressed; }
QToolButton:disabled { color: $text_disabled; }
QToolButton[variant="primary"] { background-color: $accent; color: $text_on_accent; font-weight: 600; }
QToolButton[variant="primary"]:hover { background-color: $accent_hover; }
QToolButton[variant="primary"]:pressed { background-color: $accent_pressed; }
QToolButton[variant="primary"]:disabled { background-color: $bg_sunken; color: $text_disabled; }

/* ============ Buttons ============ */
QPushButton { background-color: $bg_surface; color: $text_primary;
              border: 1px solid $border; border-radius: $radius;
              min-height: $control_height; padding: 0 $space_md; }
QPushButton:hover { background-color: $bg_hover; }
QPushButton:pressed { background-color: $bg_pressed; }
QPushButton:disabled { background-color: $bg_sunken; color: $text_disabled; border-color: $border; }
QPushButton:focus { border-color: $accent; }
QPushButton[variant="primary"] { background-color: $accent; color: $text_on_accent;
                                 border: none; font-weight: 600; }
QPushButton[variant="primary"]:hover { background-color: $accent_hover; }
QPushButton[variant="primary"]:pressed { background-color: $accent_pressed; }
QPushButton[variant="primary"]:disabled { background-color: $bg_sunken; color: $text_disabled; }
QPushButton[variant="ghost"] { background: transparent; border: none; color: $text_secondary; }
QPushButton[variant="ghost"]:hover { background-color: $bg_hover; }
QPushButton[variant="ghost"]:pressed { background-color: $bg_pressed; }
/* The variant rules outrank QPushButton:disabled, so each states its own disabled look. */
QPushButton[variant="ghost"]:disabled { background: transparent; color: $text_disabled; }
QPushButton[variant="link"] { background: transparent; border: none; color: $accent;
                              text-align: left; padding: 0; min-height: 0; }
QPushButton[variant="link"]:hover { text-decoration: underline; }
QPushButton[variant="link"]:disabled { background: transparent; color: $text_disabled;
                                       text-decoration: none; }

/* ============ Inputs ============ */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: $bg_surface; color: $text_primary;
    border: 1px solid $border; border-radius: $radius;
    min-height: $control_height; padding: 0 $space_sm; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: $accent; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
    background-color: $bg_sunken; color: $text_disabled; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: url($qss_icons/chevron-down.svg); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background-color: $bg_surface; border: 1px solid $border;
    selection-background-color: $accent_subtle; selection-color: $text_primary; outline: none; }
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button { border: none; background: transparent; width: 16px; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url($qss_icons/chevron-up.svg); width: 10px; height: 10px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url($qss_icons/chevron-down.svg); width: 10px; height: 10px; }

/* ============ Checkbox / radio ============ */
QCheckBox, QRadioButton { background: transparent; spacing: $space_sm; }
QCheckBox::indicator, QRadioButton::indicator { width: 14px; height: 14px;
    border: 1px solid $border_strong; background-color: $bg_surface; }
QCheckBox::indicator { border-radius: 2px; }
QRadioButton::indicator { border-radius: 7px; }
QCheckBox::indicator:checked { background-color: $accent; border-color: $accent;
    image: url($qss_icons/check.svg); }
QRadioButton::indicator:checked { border: 4px solid $accent; background-color: $bg_surface;
    width: 8px; height: 8px; border-radius: 8px; }
QCheckBox:disabled, QRadioButton:disabled { color: $text_disabled; }

/* ============ Tabs ============ */
QTabWidget::pane { border: none; border-top: 1px solid $border; background-color: $bg_base; }
QTabBar { background: transparent; }
/* The workspace: tool windows of a QMdiArea in tabbed view look like the tab widget */
QMdiArea QTabBar { border-bottom: 1px solid $border; }
/* Opens a tool; continues the line under the tab bar */
QToolButton#OpenToolButton { border-bottom: 1px solid $border; border-radius: 0; padding: 0 $space_sm; }
QToolButton#OpenToolButton::menu-indicator { image: none; width: 0; }
/* Tabs or windows: the one in use stays pressed. */
QToolButton#ViewButton:checked { background-color: $bg_pressed; color: $text_primary; }
QToolButton#LayoutsButton { padding-right: 20px; }
QToolButton#LayoutsButton::menu-indicator { image: url($qss_icons/chevron-down.svg);
    width: 12px; height: 12px; subcontrol-origin: padding;
    subcontrol-position: center right; right: 4px; }
/* The arrow of a button with a menu beside its command (Open LAS File(s)) */
QToolButton::menu-button { border: none; width: 16px; }
QToolButton::menu-button:hover { background-color: $bg_pressed; }
QToolButton::menu-arrow { image: url($qss_icons/chevron-down.svg); width: 12px; height: 12px; }
QTabBar::tab { background: transparent; border: none; padding: $space_sm $space_lg;
               color: $text_secondary; border-bottom: 2px solid transparent; }
/* The pages of a report (Diagnostics): many short titles side by side */
QTabBar#PageTabs::tab { padding: $space_sm $space_md; }
QTabBar::tab:hover { color: $text_primary; }
QTabBar::close-button { image: url($qss_icons/x.svg); subcontrol-position: right;
                        width: 12px; height: 12px; margin-left: 4px; border-radius: 2px; }
QTabBar::close-button:hover { background-color: $bg_hover; }
QTabBar::tab:selected { color: $text_primary; border-bottom: 2px solid $accent; }

/* ============ Tables ============ */
QTableView { background-color: $bg_surface; alternate-background-color: $bg_surface;
    border: 1px solid $border; gridline-color: transparent;
    selection-background-color: $accent_subtle; selection-color: $text_primary; }
QTableView::item { border-bottom: 1px solid $border; padding: 2px $space_sm; }
QHeaderView { background-color: $bg_base; }
QHeaderView::section { background-color: $bg_base; color: $text_secondary;
    font-size: $font_caption; font-weight: 600; border: none;
    border-bottom: 1px solid $border_strong; padding: 4px $space_sm; }
QTableCornerButton::section { background-color: $bg_base; border: none;
    border-bottom: 1px solid $border_strong; }

/* ============ Group boxes (borderless per design.md) ============ */
/* The title is drawn with the font of the box, so the caption size and the letter spacing
   of a section title (QLabel#SectionLabel) are set on the box; the widgets in it take
   their font from their own rules. */
QGroupBox { border: none; margin-top: $space_lg; padding-top: $space_xs;
            background: transparent; font-size: $font_caption; font-weight: 600;
            letter-spacing: 1px; }
QGroupBox::title { subcontrol-origin: margin; left: 0; padding: 0;
                   color: $text_muted; }

/* ============ Lists ============ */
QListWidget, QListView { background-color: $bg_surface; border: 1px solid $border;
    border-radius: $radius; outline: none; }
QListWidget::item:selected, QListView::item:selected {
    background-color: $accent_subtle; color: $text_primary; }

/* ============ Scroll areas / bars ============ */
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: $scrollbar_width; margin: 0; }
QScrollBar::handle:vertical { background: $border_strong; border-radius: 4px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: $text_muted; }
QScrollBar:horizontal { background: transparent; height: $scrollbar_width; margin: 0; }
QScrollBar::handle:horizontal { background: $border_strong; border-radius: 4px; min-width: 24px; }
QScrollBar::handle:horizontal:hover { background: $text_muted; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ============ Slider ============ */
QSlider::groove:horizontal { height: 4px; background: $bg_sunken;
    border: 1px solid $border; border-radius: 2px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: 2px; }
QSlider::sub-page:horizontal:disabled { background: $accent_muted; }
QSlider::add-page:horizontal { background: $bg_sunken; border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; height: 14px; margin: -6px 0;
    background: $bg_surface; border: 1px solid $border_strong; border-radius: 7px; }
QSlider::handle:horizontal:hover { border-color: $accent; }
QSlider::handle:horizontal:focus { border-color: $focus_ring; }

/* ============ Splitter / progress / status bar / tooltip ============ */
QSplitter::handle { background-color: $bg_base; }
QSplitter::handle:hover { background-color: $border_strong; }
/* Between the Data Browser and the workspace: a visible line, accent while it is held. */
/* The handle is 5 px wide; the stops leave the middle pixel for the line. */
QSplitter#MainSplitter::handle { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $bg_base, stop:0.4 $bg_base, stop:0.401 $border_strong, stop:0.6 $border_strong, stop:0.601 $bg_base, stop:1 $bg_base); }
QSplitter#MainSplitter::handle:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $bg_base, stop:0.4 $bg_base, stop:0.401 $accent, stop:0.6 $accent, stop:0.601 $bg_base, stop:1 $bg_base); }
QSplitter#MainSplitter::handle:pressed { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $bg_base, stop:0.4 $bg_base, stop:0.401 $accent, stop:0.6 $accent, stop:0.601 $bg_base, stop:1 $bg_base); }
/* Between the workspace and the docked Parameters window: the same line. */
QMainWindow::separator { width: 5px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $bg_base, stop:0.4 $bg_base, stop:0.401 $border_strong, stop:0.6 $border_strong, stop:0.601 $bg_base, stop:1 $bg_base); }
QMainWindow::separator:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $bg_base, stop:0.4 $bg_base, stop:0.401 $accent, stop:0.6 $accent, stop:0.601 $bg_base, stop:1 $bg_base); }
QProgressBar { background-color: $bg_sunken; border: none; border-radius: 3px;
               max-height: 6px; text-align: center; }
QProgressBar::chunk { background-color: $accent; border-radius: 3px; }
QStatusBar { background-color: $bg_base; border-top: 1px solid $border; color: $text_secondary; }
QStatusBar::item { border: none; }
QToolTip { background-color: $tooltip_bg; color: $tooltip_text;
           border: 1px solid $border_strong; padding: 4px 6px; }

/* ============ Status properties (set via themes.set_status) ============ */
QLabel[status="success"] { color: $success; }
QLabel[status="warning"] { color: $warning; }
QLabel[status="error"] { color: $error; }
QLabel[status="muted"] { color: $text_muted; }
QLabel[status="accent"] { color: $accent; }
/* Parameter fields inherited from another scope, or with a validation warning. */
QDoubleSpinBox[status="muted"], QSpinBox[status="muted"], QComboBox[status="muted"],
QCheckBox[status="muted"], QLineEdit[status="muted"] { color: $text_muted; }
QDoubleSpinBox[status="warning"], QSpinBox[status="warning"], QComboBox[status="warning"],
QLineEdit[status="warning"] { border-color: $warning; }

/* ============ Named structural widgets ============ */
QLabel#SectionLabel { color: $text_muted; font-size: $font_caption;
                      font-weight: 600; letter-spacing: 1px; }
QLabel#SubsectionLabel { color: $text_secondary; font-size: $font_caption; font-weight: 600; }
QLabel#GuideLine { font-weight: 600; }
QLabel#PlaceholderLabel { color: $text_muted; }
QFrame#SectionHeader { background: transparent; border: none; border-bottom: 1px solid $border; }
QFrame#SectionHeader:hover { background-color: $bg_hover; }
QFrame#SectionContent { background: transparent; border: none; }
QWidget#WellIndicator { background: transparent; }
QLabel#RunReason { color: $text_muted; padding-left: 8px; }
QWidget#WellIndicator QLabel { color: $text_secondary; }
QFrame#InfoStrip { background: transparent; border: none; }
QFrame#InfoStripRule { background-color: $border; max-width: 1px; }
QLabel#InfoStripLabel { color: $text_muted; font-size: $font_caption; font-weight: 600; }
QLabel#InfoStripValue { color: $text_primary; font-size: $font_subheading; font-weight: 600; }
QLabel#QcChip { font-size: $font_caption; font-weight: 600; }
QFrame#NotificationBanner { border: 1px solid $border; border-radius: $radius; }
QFrame#NotificationBanner[kind="success"] { background-color: $success_subtle; border-color: $success; }
QFrame#NotificationBanner[kind="warning"] { background-color: $warning_subtle; border-color: $warning; }
QFrame#NotificationBanner[kind="info"] { background-color: $accent_subtle; border-color: $accent; }
QFrame#NotificationBanner QLabel { background: transparent; }
QScrollArea#BannerText, QScrollArea#BannerText > QWidget,
QScrollArea#BannerText > QWidget > QWidget { background: transparent; border: none; }
QFrame#NotificationBanner QWidget#BannerButtons { background: transparent; }
QLabel#AboutTitle { font-size: $font_max; font-weight: 600; }
QLabel#StatusDot { min-width: 8px; max-width: 8px; min-height: 8px; max-height: 8px;
                   border-radius: 4px; background-color: $text_muted; }
QLabel#StatusDot[kind="ok"] { background-color: $success; }
QLabel#StatusDot[kind="warn"] { background-color: $warning; }
QDockWidget { color: $text_primary; font-weight: 600; icon-size: 14px;
    titlebar-close-icon: url($qss_icons/x.svg);
    titlebar-normal-icon: url($qss_icons/app-window.svg); }
QDockWidget::title { background-color: $bg_sunken; border-bottom: 1px solid $border;
    text-align: left; padding: 6px 0 6px $space_md; }
QDockWidget::close-button, QDockWidget::float-button { background: transparent; border: none;
    border-radius: $radius; padding: 2px; }
QDockWidget::close-button:hover, QDockWidget::float-button:hover { background-color: $bg_hover; }
QWidget#ParamsBody { background-color: $bg_base; }
QListWidget#ParamsPageList { background: transparent; border: none; padding: 4px 0; }
QListWidget#ParamsPageList::item { height: 26px; padding-left: 12px; border: none;
    border-left: 2px solid transparent; color: $text_primary; }
QListWidget#ParamsPageList::item:hover { background-color: $bg_hover; }
QListWidget#ParamsPageList::item:selected { background-color: $accent_subtle;
    color: $text_primary; border-left: 2px solid $accent; }
QListWidget#ParamsPageList::item:disabled { color: $text_muted; padding-top: 8px; }
QStackedWidget#ParamsStack { background-color: $bg_surface; border: none;
    border-left: 1px solid $border; }
QWidget#ParamsPage { background-color: $bg_surface; }
/* F3: descendants of a page are transparent so plain containers do not paint
   bg_base bands; controls that own a fill re-assert it (id selector outranks
   the type/state rules above, so every state is repeated here). */
QWidget#ParamsPage QWidget { background-color: transparent; }
QWidget#ParamsPage QLineEdit, QWidget#ParamsPage QSpinBox, QWidget#ParamsPage QDoubleSpinBox,
QWidget#ParamsPage QComboBox, QWidget#ParamsPage QTextEdit, QWidget#ParamsPage QPlainTextEdit,
QWidget#ParamsPage QAbstractItemView, QWidget#ParamsPage QPushButton,
QWidget#ParamsPage QComboBox QWidget { background-color: $bg_surface; }
QWidget#ParamsPage QLineEdit:disabled, QWidget#ParamsPage QSpinBox:disabled,
QWidget#ParamsPage QDoubleSpinBox:disabled, QWidget#ParamsPage QComboBox:disabled,
QWidget#ParamsPage QPushButton:disabled { background-color: $bg_sunken; }
QWidget#ParamsPage QPushButton:hover { background-color: $bg_hover; }
QWidget#ParamsPage QPushButton:pressed { background-color: $bg_pressed; }
QWidget#ParamsPage QPushButton[variant="primary"] { background-color: $accent; }
QWidget#ParamsPage QPushButton[variant="primary"]:hover { background-color: $accent_hover; }
QWidget#ParamsPage QPushButton[variant="primary"]:pressed { background-color: $accent_pressed; }
QWidget#ParamsPage QPushButton[variant="primary"]:disabled { background-color: $bg_sunken; }
QWidget#ParamsPage QPushButton[variant="ghost"], QWidget#ParamsPage QPushButton[variant="link"] {
    background-color: transparent; }
QWidget#ParamsPage QPushButton[variant="ghost"]:hover { background-color: $bg_hover; }
QWidget#ParamsPage QPushButton[variant="ghost"]:pressed { background-color: $bg_pressed; }
QWidget#ParamsPage QHeaderView, QWidget#ParamsPage QHeaderView::section { background-color: $bg_base; }
QWidget#ParamsPage QProgressBar { background-color: $bg_sunken; }
QWidget#ParamsPage QProgressBar::chunk { background-color: $accent; }
QWidget#ParamsPage QCheckBox::indicator, QWidget#ParamsPage QRadioButton::indicator {
    background-color: $bg_surface; }
QWidget#ParamsPage QCheckBox::indicator:checked { background-color: $accent; }
QDoubleSpinBox#CutoffValue { font-family: "$font_mono"; }
QPlainTextEdit#MethodEquation { font-family: "$font_mono"; }
QWidget#ParamsFooter { background-color: $bg_base; border-top: 1px solid $border; }
QWidget#DataBrowser { background-color: $bg_base; }
QTreeView#DataTree { background-color: $bg_base; border: none; outline: none;
    show-decoration-selected: 1; }
QTreeView#DataTree::item { height: 22px; color: $text_primary; border: none; }
QTreeView#DataTree::item:hover { background-color: $bg_hover; }
QTreeView#DataTree::item:selected { background-color: $accent_subtle; color: $text_primary; }
QTreeView#DataTree::branch { background: transparent; }
QTreeView#DataTree::branch:has-children:closed { image: url($qss_icons/chevron-right.svg); }
QTreeView#DataTree::branch:has-children:open { image: url($qss_icons/chevron-down.svg); }
"""
