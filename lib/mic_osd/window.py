"""
GTK4 Layer Shell window for mic-osd.

Creates an overlay window at the bottom center of the screen
for displaying audio visualizations.
"""

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')

try:
    gi.require_version('Gtk4LayerShell', '1.0')
    LAYER_SHELL_AVAILABLE = True
except ValueError:
    LAYER_SHELL_AVAILABLE = False

from gi.repository import Gtk, Gdk, GLib

if LAYER_SHELL_AVAILABLE:
    from gi.repository import Gtk4LayerShell

from .theme import theme


class OSDWindow(Gtk.Window):
    """
    An overlay window for displaying audio visualizations.
    
    Uses gtk4-layer-shell to create a Wayland layer surface
    that appears above all windows at the bottom of the screen.
    """
    
    def __init__(self, visualization, width=300, height=60):
        """
        Initialize the OSD window.
        
        Args:
            visualization: A BaseVisualization instance
            width: Window width in pixels
            height: Window height in pixels
        """
        super().__init__()
        
        self.visualization = visualization
        self._width = width
        self._height = height
        self.transcript_text = ""
        self.transcript_mode = "recording"
        
        # Layer shell MUST be initialized immediately after window creation
        # and BEFORE any other window configuration
        self._setup_layer_shell()
        self._setup_window()
        self._setup_drawing_area()
    
    def _setup_layer_shell(self):
        """Configure layer shell for overlay behavior."""
        if not LAYER_SHELL_AVAILABLE:
            raise RuntimeError('GTK4 layer shell is required for the non-focusable microphone overlay')
        if not Gtk4LayerShell.is_supported():
            raise RuntimeError('GTK4 layer shell is unavailable on this display; refusing a focusable fallback')
        
        # Initialize layer shell - MUST be called before window is realized
        Gtk4LayerShell.init_for_window(self)
        
        # Set namespace for window rules
        Gtk4LayerShell.set_namespace(self, "mic-osd")
        
        # Put on overlay layer (above everything)
        Gtk4LayerShell.set_layer(self, Gtk4LayerShell.Layer.OVERLAY)
        
        # Anchor to bottom only (centers horizontally)
        Gtk4LayerShell.set_anchor(self, Gtk4LayerShell.Edge.BOTTOM, True)
        Gtk4LayerShell.set_anchor(self, Gtk4LayerShell.Edge.LEFT, False)
        Gtk4LayerShell.set_anchor(self, Gtk4LayerShell.Edge.RIGHT, False)
        Gtk4LayerShell.set_anchor(self, Gtk4LayerShell.Edge.TOP, False)
        
        # Margin from bottom
        Gtk4LayerShell.set_margin(self, Gtk4LayerShell.Edge.BOTTOM, 130)
        
        # Don't reserve exclusive space
        Gtk4LayerShell.set_exclusive_zone(self, -1)
        
        # No keyboard input
        Gtk4LayerShell.set_keyboard_mode(self, Gtk4LayerShell.KeyboardMode.NONE)
    
    def _setup_window(self):
        """Configure basic window properties."""
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_default_size(self._width, self._height)
        
        # Make window transparent
        self.add_css_class('mic-osd-window')
    
    def _setup_drawing_area(self):
        """Set up the Cairo drawing area."""
        self.drawing_area = Gtk.DrawingArea()
        self.drawing_area.set_content_width(self._width)
        self.drawing_area.set_content_height(self._height)
        self.drawing_area.set_draw_func(self._on_draw)
        self.set_child(self.drawing_area)
    
    def _on_draw(self, area, cr, width, height):
        """
        Called when the drawing area needs to be redrawn.
        
        Args:
            area: The DrawingArea widget
            cr: Cairo context
            width: Available width
            height: Available height
        """
        self.visualization.draw_background(cr, width, height)

        if self.transcript_mode in ("processing", "final"):
            self._draw_transcript(cr, 14, 14, width - 28, height - 28, self.transcript_text)
            return

        waveform_height = min(78, max(58, int(height * 0.38)))
        cr.save()
        cr.rectangle(0, 0, width, waveform_height)
        cr.clip()
        self.visualization.draw(cr, width, waveform_height)
        cr.restore()

        border_color = theme.border
        if border_color:
            if len(border_color) == 3:
                cr.set_source_rgba(border_color[0], border_color[1], border_color[2], 0.35)
            else:
                cr.set_source_rgba(border_color[0], border_color[1], border_color[2], min(border_color[3], 0.35))
            cr.set_line_width(1)
            cr.move_to(12, waveform_height + 1)
            cr.line_to(width - 12, waveform_height + 1)
            cr.stroke()

        self._draw_transcript(
            cr,
            14,
            waveform_height + 12,
            width - 28,
            height - waveform_height - 24,
            self.transcript_text,
        )
    
    def _text_width(self, cr, text: str) -> float:
        extents = cr.text_extents(text)
        return extents.width if hasattr(extents, "width") else extents[2]

    def _wrap_text(self, cr, text: str, max_width: int):
        lines = []
        for paragraph in (text or "").splitlines():
            if not paragraph.strip():
                lines.append("")
                continue

            current = ""
            for word in paragraph.split():
                candidate = word if not current else f"{current} {word}"
                if self._text_width(cr, candidate) <= max_width:
                    current = candidate
                    continue

                if current:
                    lines.append(current)
                    current = ""

                if self._text_width(cr, word) <= max_width:
                    current = word
                    continue

                piece = ""
                for char in word:
                    candidate_piece = piece + char
                    if self._text_width(cr, candidate_piece) <= max_width:
                        piece = candidate_piece
                    else:
                        if piece:
                            lines.append(piece)
                        piece = char
                current = piece

            if current:
                lines.append(current)
        return lines

    def _draw_transcript(self, cr, x: int, y: int, width: int, height: int, text: str):
        if height <= 0:
            return

        cr.save()
        cr.rectangle(x, y, width, height)
        cr.clip()

        text_color = theme.text
        cr.set_source_rgba(*text_color)
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(14)

        line_height = 18
        lines = self._wrap_text(cr, text or "", width)
        max_lines = max(1, int(height // line_height))
        visible_lines = lines[-max_lines:]
        start_y = y + max(14, height - (len(visible_lines) * line_height)) + 1

        for line in visible_lines:
            cr.move_to(x, start_y)
            cr.show_text(line)
            start_y += line_height

        cr.restore()

    def update(self, level: float, samples=None, transcript_text: str = "", transcript_mode: str = "recording"):
        """
        Update the visualization with new audio data.
        
        Args:
            level: Audio level (0.0 to 1.0)
            samples: Raw audio samples (optional)
        """
        self.visualization.update(level, samples)
        self.transcript_text = transcript_text or ""
        self.transcript_mode = transcript_mode or "recording"
        self.drawing_area.queue_draw()
    
    def set_visualization(self, visualization):
        """Change the visualization type."""
        self.visualization = visualization
        self.drawing_area.queue_draw()
    
    def make_click_through(self):
        """
        Make the window click-through (input passes to windows below).
        
        This needs to be called after the window is realized.
        """
        # For layer shell windows, we just need to not set keyboard mode
        # The default is already non-interactive
        pass


def load_css(css_path=None):
    """
    Load CSS styling for the OSD.
    
    Args:
        css_path: Path to CSS file (optional)
    """
    css_provider = Gtk.CssProvider()
    
    default_css = """
    .mic-osd-window {
        background-color: transparent;
    }
    """
    
    if css_path:
        try:
            css_provider.load_from_path(css_path)
        except GLib.Error:
            css_provider.load_from_string(default_css)
    else:
        css_provider.load_from_string(default_css)
    
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(),
        css_provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
