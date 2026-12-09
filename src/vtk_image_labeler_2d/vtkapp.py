import os
import sys


def _smoke_requested():
    """Windowed Windows builds often omit argv. Read the real command line too."""
    if "--smoke-test" in sys.argv:
        return True
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        get_command_line = ctypes.windll.kernel32.GetCommandLineW
        to_argv = ctypes.windll.shell32.CommandLineToArgvW
        local_free = ctypes.windll.kernel32.LocalFree
        get_command_line.restype = ctypes.c_wchar_p
        to_argv.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
        to_argv.restype = ctypes.POINTER(ctypes.c_wchar_p)
        argc = ctypes.c_int(0)
        argv_p = to_argv(get_command_line(), ctypes.byref(argc))
        if not argv_p:
            return False
        args = [argv_p[i] for i in range(int(argc.value))]
        local_free(argv_p)
        return "--smoke-test" in args
    except Exception:
        return False


def _run_smoke_test():
    """Exit after imports. A windowed failure dialog would hang CI for the whole timeout."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if getattr(sys, "frozen", False):
        path = os.path.join(os.path.dirname(sys.executable), "smoke_result.txt")
    else:
        path = os.path.join(os.getcwd(), "smoke_result.txt")
    try:
        from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor  # noqa: F401
        import itkvtk  # noqa: F401
        import nnunet_client_manager  # noqa: F401

        with open(path, "w", encoding="utf-8") as handle:
            handle.write("SMOKE_OK\n")
        print("SMOKE_OK", flush=True)
        os._exit(0)
    except BaseException as exc:
        detail = f"{type(exc).__name__}: {exc}"
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(f"SMOKE_FAIL\n{detail}\n")
        except OSError:
            pass
        print("SMOKE_FAIL", detail, flush=True)
        os._exit(1)


if __name__ == "__main__" and _smoke_requested():
    _run_smoke_test()

from cli_args import project_image_path, resolve_cli_project_path
import vtk
from PyQt5.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget, QSlider, QLabel, QHBoxLayout
from PyQt5.QtCore import Qt
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, 
    QFileDialog, QVBoxLayout, QSlider, QPushButton, QLabel, QWidget, QMenuBar, QAction, QToolBar, QDockWidget, QListWidget, QHBoxLayout, QPushButton, QCheckBox, QLineEdit
)
from PyQt5.QtWidgets import QWidget, QHBoxLayout, QCheckBox, QLabel, QListWidgetItem, QColorDialog
from PyQt5.QtGui import QPixmap, QImage, QPainter, QColor, QPen, QIcon

from logger import logger
from vtk_tools import apply_display_orientation, view_center_world, world_to_view_vector


class Panning:
    def __init__(self, viewer=None):
        self.viewer = viewer
        self.interactor = viewer.interactor
        self.left_button_is_pressed = False
        self.last_mouse_position = None
        self.enabled = False

    def enable(self, enabled=True):
        self.enabled = enabled

        if enabled:
            self.left_button_press_observer = self.interactor.AddObserver("LeftButtonPressEvent", self.on_left_button_press)
            self.mouse_move_observer = self.interactor.AddObserver("MouseMoveEvent", self.on_mouse_move)
            self.left_button_release_observer = self.interactor.AddObserver("LeftButtonReleaseEvent", self.on_left_button_release)
        else:    
            self.interactor.RemoveObserver(self.left_button_press_observer)
            self.interactor.RemoveObserver(self.mouse_move_observer)
            self.interactor.RemoveObserver(self.left_button_release_observer)   
            self.last_mouse_position = None

        if enabled:
            self.viewer.setCursor(Qt.OpenHandCursor)  # Change cursor for panning mode
        else:
            self.viewer.setCursor(Qt.ArrowCursor)  # Reset cursor
        
        print(f"Panning mode: {'enabled' if enabled else 'disabled'}")
    
    def on_left_button_press(self, obj, event):
        if not self.enabled:
            return
        
        self.left_button_is_pressed = True
        self.last_mouse_position = self.interactor.GetEventPosition()

    def on_mouse_move(self, obj, event):
        if not self.enabled:
            return

        if self.left_button_is_pressed:
            self.perform_panning()

        self.viewer.render_window.Render()

    def on_left_button_release(self, obj, event):
        if not self.enabled:
            return
        
        self.left_button_is_pressed = False
        self.last_mouse_position = None

    def perform_panning(self):
        """Perform panning based on mouse movement, keeping the pointer fixed on the same point in the image."""
        current_mouse_position = self.interactor.GetEventPosition()

        if self.last_mouse_position:
            
            renderer = self.viewer.get_renderer()
            
            # Get the camera and renderer
            camera = renderer.GetActiveCamera()

            # Convert mouse positions to world coordinates
            picker = vtk.vtkWorldPointPicker()

            # Pick world coordinates for the last mouse position
            picker.Pick(self.last_mouse_position[0], self.last_mouse_position[1], 0, renderer)
            last_world_position = picker.GetPickPosition()

            # Pick world coordinates for the current mouse position
            picker.Pick(current_mouse_position[0], current_mouse_position[1], 0, renderer)
            current_world_position = picker.GetPickPosition()

            # Compute the delta in world coordinates
            delta_world = [
                last_world_position[0] - current_world_position[0],
                last_world_position[1] - current_world_position[1],
                last_world_position[2] - current_world_position[2],
            ]
            # The camera lives in the (possibly y-mirrored) display space.
            delta_world = world_to_view_vector(camera, delta_world)

            # Update the camera position and focal point
            camera.SetFocalPoint(
                camera.GetFocalPoint()[0] + delta_world[0],
                camera.GetFocalPoint()[1] + delta_world[1],
                camera.GetFocalPoint()[2] + delta_world[2],
            )
            camera.SetPosition(
                camera.GetPosition()[0] + delta_world[0],
                camera.GetPosition()[1] + delta_world[1],
                camera.GetPosition()[2] + delta_world[2],
            )

            # Render the updated scene
            self.viewer.render_window.Render()

        # Update the last mouse position
        self.last_mouse_position = current_mouse_position
        

class Zooming:
    def __init__(self, viewer=None):
        self.viewer = viewer
        self.interactor = viewer.interactor
        self.enabled = False
        self.zoom_in_factor = 1.2
        self.zoom_out_factor = 0.8

        self.interactor.AddObserver("MouseWheelForwardEvent", self.on_mouse_wheel_forward)
        self.interactor.AddObserver("MouseWheelBackwardEvent", self.on_mouse_wheel_backward)

    def enable(self, enabled=True):
        self.enabled = enabled
        print(f"Zooming mode: {'enabled' if enabled else 'disabled'}")

    def _ctrl_held(self, interactor):
        if interactor is not None:
            try:
                if interactor.GetControlKey():
                    return True
            except Exception:
                pass
        from PyQt5.QtCore import Qt
        from PyQt5.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return False
        return bool(app.keyboardModifiers() & Qt.ControlModifier)

    def _wheel_zooms(self, interactor):
        return self.enabled or self._ctrl_held(interactor)

    def on_mouse_wheel_forward(self, obj, event):
        if not self._wheel_zooms(obj):
            return

        self.zoom_in()
        self.viewer.render_window.Render()

    def on_mouse_wheel_backward(self, obj, event):
        if not self._wheel_zooms(obj):
            return

        self.zoom_out()
        self.viewer.render_window.Render()

    def zoom_in(self):
        """Zoom in the camera."""
        camera = self.viewer.get_renderer().GetActiveCamera()
        camera.Zoom(self.zoom_in_factor)  
        
        self.viewer.get_render_window().Render()

    def zoom_out(self):
        """Zoom out the camera."""
        camera = self.viewer.get_renderer().GetActiveCamera()
        camera.Zoom(self.zoom_out_factor)  
        
        self.viewer.get_render_window().Render()

    def zoom_reset(self):
        if self.viewer.fit_image_to_view():
            return
        camera = self.viewer.get_renderer().GetActiveCamera()
        if camera.GetParallelProjection():
            self.viewer.get_renderer().ResetCamera()
        else:
            camera.SetPosition(0.0, 0.0, 1000.0)
            camera.SetFocalPoint(0.0, 0.0, 0.0)
            camera.SetViewUp(0.0, 1.0, 0.0)
            self.viewer.get_renderer().ResetCameraClippingRange()
        self.viewer.get_render_window().Render()

class LineWidget:
    def __init__(self, vtk_image, pt1_w, pt2_w, line_color_vtk=[1,0,0], line_width=2, renderer=None):
        # Create a ruler using vtkLineWidget2
        widget = vtk.vtkLineWidget2()
        representation = vtk.vtkLineRepresentation()
        widget.SetRepresentation(representation)

        # Set initial position of the ruler
        representation.SetPoint1WorldPosition(pt1_w)
        representation.SetPoint2WorldPosition(pt2_w)
        representation.GetLineProperty().SetColor(line_color_vtk[0],line_color_vtk[1],line_color_vtk[2])  
        representation.GetLineProperty().SetLineWidth(line_width)
        representation.SetVisibility(True)

        representation.text_actor = vtk.vtkTextActor()
        representation.text_actor.GetTextProperty().SetFontSize(12)
        representation.text_actor.GetTextProperty().SetColor(1, 1, 1)  # White color
        
        renderer.AddActor2D(representation.text_actor)

        interactor = renderer.GetRenderWindow().GetInteractor()

        # Set interactor and enable interaction
        if interactor:
            widget.SetInteractor(interactor)

        self.widget = widget
        self.representation = representation
        self.interactor = interactor
        self.renderer = renderer
        self.color_vtk = line_color_vtk
        self.line_width = line_width
        self.vtk_image = vtk_image

        # Attach a callback to update distance when the ruler is moved
        widget.AddObserver("InteractionEvent", lambda obj, event: self._on_interaction())

        # Attach the camera observer
        self.renderer.GetActiveCamera().AddObserver("ModifiedEvent", lambda obj, event: self.update_ruler_distance())

        # Attach the window resize observer
        self.renderer.GetRenderWindow().AddObserver("WindowResizeEvent", lambda obj, event: self.update_ruler_distance())

        self.update_ruler_distance()
    
    def world_to_display(self, renderer, world_coordinates):
        """Convert world coordinates to display coordinates."""
        display_coordinates = [0.0, 0.0, 0.0]
        renderer.SetWorldPoint(*world_coordinates, 1.0)
        renderer.WorldToDisplay()
        display_coordinates = renderer.GetDisplayPoint()
        return display_coordinates

    def update_ruler_distance(self):

        representation = self.representation

        # Calculate the distance
        point1 = representation.GetPoint1WorldPosition()
        point2 = representation.GetPoint2WorldPosition()
        distance = ((point2[0] - point1[0]) ** 2 +
                    (point2[1] - point1[1]) ** 2 +
                    (point2[2] - point1[2]) ** 2) ** 0.5

        # Update the text actor position 
        midpoint_w = [(point1[i] + point2[i]) / 2 for i in range(3)]
        midpoint_screen = self.world_to_display(self.renderer, midpoint_w)
        representation.text_actor.SetInput(f"{distance:.2f} mm")
        representation.text_actor.SetPosition(midpoint_screen[0], midpoint_screen[1])

    def _on_interaction(self):
        self.update_ruler_distance()
        moved = getattr(self, "on_moved", None)
        if moved:
            moved(self)       


class VTKViewer(QWidget):
    def __init__(self, parent=None, main_window=None):
        super().__init__(parent)
    
        if main_window is not None:
            self.main_window = main_window

        background_color = (0.5, 0.5, 0.5)

        # Create a VTK Renderer
        self.base_renderer = vtk.vtkRenderer()
        self.base_renderer.SetLayer(0)
        self.base_renderer.SetBackground(*background_color)  # Set background to gray
        self.base_renderer.GetActiveCamera().SetParallelProjection(True)
        apply_display_orientation(self.base_renderer.GetActiveCamera())
        self.base_renderer.SetInteractive(True)

        # Create a VTK Renderer for the brush actor
        #self.brush_renderer = vtk.vtkRenderer()
        #self.brush_renderer.SetLayer(1)  # Higher layer index
        #self.brush_renderer.SetBackground(*background_color)  # Transparent background

        # Create a QVTKRenderWindowInteractor
        self.vtk_widget = QVTKRenderWindowInteractor(self)
        self.render_window = self.vtk_widget.GetRenderWindow()  # Retrieve the render window
        #self.render_window.SetNumberOfLayers(2)
        self.render_window.AddRenderer(self.base_renderer)
        #self.render_window.AddRenderer(self.brush_renderer)

        # Set up interactor style
        self.interactor = self.render_window.GetInteractor()
        self.interactor_style = vtk.vtkInteractorStyleUser()
        self.interactor.SetInteractorStyle(self.interactor_style)

        # Layout for embedding the VTK widget
        layout = QVBoxLayout()
        layout.addWidget(self.vtk_widget)
        self.setLayout(layout)

        # Connect mouse events
        self.interactor.AddObserver("LeftButtonPressEvent", self.on_left_button_press)
        self.interactor.AddObserver("LeftButtonReleaseEvent", self.on_left_button_release)
        self.interactor.AddObserver("MouseMoveEvent", self.on_mouse_move)

        self.rulers = []
        self.vtk_image = None
        self._fit_when_resized = False

        self.zooming = Zooming(viewer=self)
        self.panning = Panning(viewer=self)
        self.render_window.AddObserver("WindowResizeEvent", self._on_render_window_resize)  

    def clear(self):
        # Remove the previous image actor if it exists
        if hasattr(self, 'image_actor') and self.image_actor is not None:
            self.get_renderer().RemoveActor(self.image_actor)
            self.image_actor = None

        self.vtk_image = None

        self.render()

    def print_status(self, msg):
        if self.main_window is not None:
            self.main_window.print_status(msg)

    def get_vtk_image(self):
        return self.vtk_image
    
    def set_vtk_image(self, vtk_image, window, level):

        # reset first
        self.clear()

        self.vtk_image = vtk_image
                
        # Connect reader to window/level filter
        self.window_level_filter = vtk.vtkImageMapToWindowLevelColors()
        #self.window_level_filter.SetOutputFormatToRGB()
        self.window_level_filter.SetInputData(vtk_image)
        self.window_level_filter.SetWindow(window)
        self.window_level_filter.SetLevel(level)
        self.window_level_filter.Update()

        self.image_actor = vtk.vtkImageActor()
        self.image_actor.GetMapper().SetInputConnection(self.window_level_filter.GetOutputPort())

        self.get_renderer().AddActor(self.image_actor)
        apply_visibility = None
        main_window = getattr(self, "main_window", None)
        if main_window is not None:
            apply_visibility = getattr(main_window, "_apply_base_image_visibility", None)
        if apply_visibility:
            apply_visibility()
        if not self.fit_image_to_view():
            self.get_renderer().ResetCamera()
            self.get_render_window().Render()

    def fit_image_to_view(self):
        """Center the image and scale it so the whole image sits in the view."""
        if self.vtk_image is None or getattr(self, "image_actor", None) is None:
            return False
        size = self.render_window.GetSize()
        viewport_width = int(size[0])
        viewport_height = int(size[1])
        if viewport_width < 2 or viewport_height < 2:
            self._fit_when_resized = True
            return False
        bounds = self.image_actor.GetBounds()
        image_width = abs(bounds[1] - bounds[0])
        image_height = abs(bounds[3] - bounds[2])
        scale = parallel_scale_to_fit(
            image_width, image_height, viewport_width, viewport_height
        )
        if scale is None:
            self._fit_when_resized = True
            return False
        self.get_renderer().ResetCamera()
        camera = self.get_renderer().GetActiveCamera()
        camera.SetParallelProjection(True)
        camera.SetParallelScale(scale)
        self.get_renderer().ResetCameraClippingRange()
        self._fit_when_resized = False
        self.render_window.Render()
        return True

    def _on_render_window_resize(self, obj, event):
        if self._fit_when_resized:
            self.fit_image_to_view()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fit_when_resized:
            self.fit_image_to_view()

    def get_renderer(self):
        return self.base_renderer
    
    def get_render_window(self):
        return self.render_window
    
    def get_camera_info(self):
        """Retrieve the camera's position and direction in the world coordinate system."""
        camera = self.base_renderer.GetActiveCamera()

        # Get the camera origin (position in world coordinates)
        camera_position = camera.GetPosition()

        # Get the focal point (the point the camera is looking at in world coordinates)
        focal_point = camera.GetFocalPoint()

        # Compute the view direction (vector from camera position to focal point)
        view_direction = [
            focal_point[0] - camera_position[0],
            focal_point[1] - camera_position[1],
            focal_point[2] - camera_position[2],
        ]

        # Normalize the view direction
        magnitude = (view_direction[0] ** 2 + view_direction[1] ** 2 + view_direction[2] ** 2) ** 0.5
        view_direction = [component / magnitude for component in view_direction]

        print(f"Camera Position (Origin): {camera_position}")
        print(f"Focal Point: {focal_point}")
        print(f"View Direction: {view_direction}")

        return camera_position, focal_point, view_direction


    def print_camera_viewport_info(self):
        """Print the viewport and camera information."""
        # Get the renderer and camera
        renderer = self.base_renderer
        camera = renderer.GetActiveCamera()

        # Viewport settings
        viewport = renderer.GetViewport()
        print(f"Viewport: {viewport}")  # Returns (xmin, ymin, xmax, ymax)

        # Camera position and orientation
        position = camera.GetPosition()
        focal_point = camera.GetFocalPoint()
        view_up = camera.GetViewUp()

        print(f"Camera Position: {position}")
        print(f"Focal Point: {focal_point}")
        print(f"View Up Vector: {view_up}")

        # Parallel scale (if in parallel projection mode)
        if camera.GetParallelProjection():
            parallel_scale = camera.GetParallelScale()
            print(f"Parallel Scale: {parallel_scale}")

        # Clipping range (near and far clipping planes)
        clipping_range = camera.GetClippingRange()
        print(f"Clipping Range: {clipping_range}")

    def add_ruler(self):
        """Add a ruler to the center of the current view and enable interaction."""
        camera = self.get_renderer().GetActiveCamera()
        focal_point = view_center_world(self.get_renderer())
        view_extent = camera.GetParallelScale()  # Approximate size of the visible area

        # Calculate ruler start and end points
        start_point = [focal_point[0] - view_extent / 6, focal_point[1], focal_point[2]+0.1]
        end_point = [focal_point[0] + view_extent / 6, focal_point[1], focal_point[2]+0.1]

        # Create a ruler using vtkLineWidget2
        line_widget = LineWidget(
            vtk_image=self.vtk_image,
            pt1_w=start_point, 
            pt2_w=end_point, 
            line_color_vtk=[1,0,0], 
            line_width=2, 
            renderer=self.get_renderer())
        
        line_widget.widget.On()
        line_widget.on_moved = self._on_ruler_moved

        # Add the ruler to the list for management
        self.rulers.append(line_widget)

        self.get_render_window().Render()

    def _on_ruler_moved(self, ruler):
        listener = getattr(self, "profile_listener", None)
        if listener:
            listener(ruler)

    def on_left_button_press(self, obj, event):
        self.left_button_is_pressed = True

    def on_mouse_move(self, obj, event):
        self.print_mouse_coordiantes()
        self.render_window.Render()

    def print_mouse_coordiantes(self):
        """Update brush position and print mouse position details when inside the image."""
        mouse_pos = self.interactor.GetEventPosition()

        # Use a picker to get world coordinates
        picker = vtk.vtkWorldPointPicker()
        picker.Pick(mouse_pos[0], mouse_pos[1], 0, self.get_renderer())

        # Get world position
        world_pos = picker.GetPickPosition()

        # Check if the world position is valid
        if not picker.GetPickPosition():
            print("Mouse is outside the render area.")
            return

        # Get the image data
        vtk_image = self.vtk_image
        if not vtk_image:
            print("No image loaded.")
            return

        # Get image properties
        dims = vtk_image.GetDimensions()
        spacing = vtk_image.GetSpacing()
        origin = vtk_image.GetOrigin()

        # Convert world coordinates to image index
        image_index = [
            int((world_pos[0] - origin[0]) / spacing[0] + 0.5),
            int((world_pos[1] - origin[1]) / spacing[1] + 0.5),
            int((world_pos[2] - origin[2]) / spacing[2] + 0.5)
        ]

        # Check if the index is within bounds
        if not (0 <= image_index[0] < dims[0] and 0 <= image_index[1] < dims[1] and 0 <= image_index[2] < dims[2]):
            # Print details
            self.print_status(f"Point - World: ({world_pos[0]:.2f}, {world_pos[1]:.2f}))")
            return

        # Get the pixel value
        scalars = vtk_image.GetPointData().GetScalars()
        flat_index = image_index[2] * dims[0] * dims[1] + image_index[1] * dims[0] + image_index[0]
        pixel_value = scalars.GetTuple1(flat_index)

        # Print details
        self.print_status(f"Point - World: ({world_pos[0]:.2f}, {world_pos[1]:.2f}) Index: ({image_index[0]}, {image_index[1]}), Value: {pixel_value} )")
        
        

    def on_left_button_release(self, obj, event):
        self.left_button_is_pressed = False

    def center_image(self):
        
        dims = self.vtk_image.GetDimensions()
        spacing = self.vtk_image.GetSpacing()
        original_origin = self.vtk_image.GetOrigin()

        # Calculate the center of the image in world coordinates
        center = [
            original_origin[0] + (dims[0] * spacing[0]) / 2.0,
            original_origin[1] + (dims[1] * spacing[1]) / 2.0,
            original_origin[2] + (dims[2] * spacing[2]) / 2.0,
        ]

        # Shift the origin to center the image in the world coordinate system
        new_origin = [
            original_origin[0] - center[0],
            original_origin[1] - center[1],
            0.0,
        ]
        self.vtk_image.SetOrigin(new_origin)
        
        print('new_origin: ', new_origin)

        self.image_original_origin = original_origin


    def print_properties(self):
        """Print the properties of the camera, image, and line widgets."""
        # Camera properties
        camera = self.base_renderer.GetActiveCamera()
        print("Camera Properties:")
        print(f"  Position: {camera.GetPosition()}")
        print(f"  Focal Point: {camera.GetFocalPoint()}")
        print(f"  View Up: {camera.GetViewUp()}")
        print(f"  Clipping Range: {camera.GetClippingRange()}")
        print(f"  Parallel Scale: {camera.GetParallelScale()}")
        print()

        # Image properties
        if self.vtk_image:
            dims = self.vtk_image.GetDimensions()
            spacing = self.vtk_image.GetSpacing()
            origin = self.vtk_image.GetOrigin()
            print("Image Properties:")
            print(f"  Dimensions: {dims}")
            print(f"  Spacing: {spacing}")
            print(f"  Origin: {origin}")
            print()

        # Line widget properties
        if self.rulers:
            print("Line Widget Properties:")
            for idx, line_widget in enumerate(self.rulers, start=1):
                representation = line_widget.GetRepresentation()
                point1 = representation.GetPoint1WorldPosition()
                point2 = representation.GetPoint2WorldPosition()
                print(f"  Line Widget {idx}:")
                print(f"    Point 1: {point1}")
                print(f"    Point 2: {point2}")
                print()
        else:
            print("No Line Widgets Present.")

    def reset_camera_parameters(self):
        """Align the camera viewport center to the center of the loaded image."""
        if self.vtk_image is None:
            print("No image data loaded.")
            return

        # Get the image center
        dims = self.vtk_image.GetDimensions()
        spacing = self.vtk_image.GetSpacing()
        origin = self.vtk_image.GetOrigin()

        # Calculate the center of the image in world coordinates
        image_center = [
            origin[0] + (dims[0] * spacing[0]) / 2.0,
            origin[1] + (dims[1] * spacing[1]) / 2.0,
            origin[2] + (dims[2] * spacing[2]) / 2.0,
        ]

        # Set the camera parameters
        camera = self.base_renderer.GetActiveCamera()

        # Position the camera at the center of the image, slightly offset in Z
        camera.SetPosition(image_center[0], image_center[1], image_center[2] + 100)  # Adjust Z for visibility

        # Set the focal point to the center of the image
        camera.SetFocalPoint(image_center)

        # Set the view-up vector
        camera.SetViewUp(0.0, -1.0, 0.0)  # Y-axis up in world coordinates

        # Adjust the parallel scale to fit the image height
        camera.SetParallelScale((dims[1] * spacing[1]) / 2.0)

        # Reset the clipping range for visibility
        camera.SetClippingRange(1, 1000)

        print(f"Camera aligned to image center: {image_center}")
        print(f"Camera Position: {camera.GetPosition()}")
        print(f"Camera Focal Point: {camera.GetFocalPoint()}")
        print(f"Camera View Up: {camera.GetViewUp()}")

        # Render the changes
        self.render_window.Render()
            
    def toggle_base_image(self, visible):
        """Toggle the visibility of the base image."""
        self.base_image_visible = visible
        self.image_actor.SetVisibility(self.base_image_visible)
        self.render_window.Render()

    def toggle_panning_mode(self, checked):
        """Enable or disable panning mode."""
        self.panning.enable(checked)

    def toggle_zooming_mode(self, checked):
        """Enable or disable panning mode."""
        self.zooming.enable(checked)
  
    def toggle_paintbrush(self, enabled):
        """Enable or disable the paintbrush tool."""
        self.painting_enabled = enabled
        self.brush_actor.SetVisibility(enabled)  # Show brush if enabled
        self.render_window.Render()

    def render(self):
        self.get_render_window().Render()


from PyQt5.QtWidgets import QWidget, QVBoxLayout, QListWidget, QPushButton, QToolButton, QHBoxLayout
import os

# Construct paths to the icons
current_dir = os.path.dirname(__file__)
brush_icon_path = os.path.join(current_dir, "icons", "brush.png")
eraser_icon_path = os.path.join(current_dir, "icons", "eraser.png")
reset_zoom_icon_path = os.path.join(current_dir, "icons", "reset_zoom.png")




def is_dicom(file_path):
    import pydicom 

    """Check if the file is a valid DICOM file using pydicom."""
    try:
        # Attempt to read the file as a DICOM
        ds = pydicom.dcmread(file_path, stop_before_pixels=True)
        # If no exception occurs, it's a valid DICOM
        return True
    except pydicom.errors.InvalidDicomError:
        return False
    except Exception as e:
        print(f"Error reading file: {e}")
        return False

from PyQt5.QtWidgets import QMessageBox

from PyQt5.QtCore import QByteArray, QEvent, QSettings, QTimer

from view_state import (
    as_bool,
    dicom_window_level,
    dock_object_name,
    format_window_level,
    parallel_scale_to_fit,
    parse_window_level,
    slider_bounds,
    window_level_settings_key,
)

def _project_dir():
    """Repo root in a source checkout; folder of the executable when frozen."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, os.pardir, os.pardir))
    if os.path.isfile(os.path.join(root, "pyproject.toml")):
        return root
    return here


def _resource_dir():
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def _settings_path():
    """Settings stay at the project root, not inside the package directory."""
    return os.path.join(_project_dir(), "_settings.conf")


def _settings_bytes(value):
    """QSettings IniFormat may hand back geometry as str or bytes."""
    if value is None:
        return None
    if isinstance(value, QByteArray):
        return value if not value.isEmpty() else None
    if isinstance(value, bytes):
        return QByteArray(value) if value else None
    if isinstance(value, str) and value.startswith("@ByteArray(") and value.endswith(")"):
        payload = value[len("@ByteArray("):-1]
        try:
            raw = payload.encode("latin1", errors="ignore").decode("unicode_escape").encode("latin1", errors="ignore")
        except Exception:
            return None
        return QByteArray(raw) if raw else None
    return None


settings = QSettings(_settings_path(), QSettings.IniFormat)


from vtk_segmentation_list_manager import SegmentationListManager
from vtk_point_list_manager import PointListManager
from vtk_line_list_manager import LineListManager
from vtk_rect_list_manager import RectListManager

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        # exclusive QActions
        self.exclusive_actions = []
        self.managers = []
        self.vtk_image = None
        self._manager_visibility_actions = []
        self._manager_dock_open = {}
        self._restoring_ui = True
        self._accept_ui_saves = False
        self._first_show_done = False
        self._pending_maximized = False

        ### init ui ###    
        self.setWindowTitle("Image Labeler 2D")
        self.setGeometry(100, 100, 1024, 786)

        self.main_widget = QWidget()
        self.layout = QVBoxLayout()

        # VTK Viewer
        self.vtk_viewer = VTKViewer(parent = self, main_window = self)
        self.layout.addWidget(self.vtk_viewer)

        self.main_widget.setLayout(self.layout)
        self.setCentralWidget(self.main_widget)

        # Add the menus and toolbars
        self.create_menu()
        self.create_file_toolbar()
        self.create_view_toolbar()

        ##########################
        # Segmentation List Manager
        self.segmentation_list_manager = SegmentationListManager(self.vtk_viewer, "Segmentations")
        self.segmentation_list_manager.get_nnunet_prediction_context = self.get_nnunet_prediction_context
        toolbar, dock = self.segmentation_list_manager.setup_ui()
        if toolbar is not None:
            self.addToolBar(Qt.TopToolBarArea, toolbar)
        if dock is not None:
            self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.add_exclusive_actions(self.segmentation_list_manager.get_exclusive_actions()) 
        self.segmentation_list_manager.log_message.connect(self.handle_log_message) # Connect log messages to a handler
        self.managers.append(self.segmentation_list_manager)
        self.segmentation_list_dock_widget = dock
        self._prepare_manager_dock(self.segmentation_list_manager, dock)
        self.add_manager_visibility_toggle_menu(self.segmentation_list_manager, True)
        

        ##########################
        # Point List Manager
        self.point_list_manager = PointListManager(self.vtk_viewer, "Points")
        toolbar, dock = self.point_list_manager.setup_ui()
        if toolbar is not None:
            self.addToolBar(Qt.TopToolBarArea, toolbar)
        if dock is not None:
            self.addDockWidget(Qt.RightDockWidgetArea, dock)

        self.add_exclusive_actions(self.point_list_manager.get_exclusive_actions())
        self.point_list_manager.log_message.connect(self.handle_log_message) # Connect log messages to a handler
        self.managers.append(self.point_list_manager)
        self.point_list_dock_widget = dock
        self._prepare_manager_dock(self.point_list_manager, dock)
        self.add_manager_visibility_toggle_menu(self.point_list_manager, True)

        self.tabifyDockWidget(self.segmentation_list_dock_widget, self.point_list_dock_widget)

        ##########################
        # Line List Manager
        self.line_list_manager = LineListManager(self.vtk_viewer, "Lines")
        self.line_list_manager.profile_listener = self._activate_profile_line
        self.line_list_manager.profile_requested.connect(self.show_line_profile)
        self.vtk_viewer.profile_listener = self._activate_profile_ruler
        toolbar, dock = self.line_list_manager.setup_ui()
        if toolbar is not None:
            self.addToolBar(Qt.TopToolBarArea, toolbar)
        if dock is not None:
            self.addDockWidget(Qt.RightDockWidgetArea, dock)

        self.add_exclusive_actions(self.line_list_manager.get_exclusive_actions())
        self.line_list_manager.log_message.connect(self.handle_log_message) # Connect log messages to a handler
        self.managers.append(self.line_list_manager)
        self.line_list_dock_widget = dock
        self._prepare_manager_dock(self.line_list_manager, dock)
        self.add_manager_visibility_toggle_menu(self.line_list_manager, True)

        self.tabifyDockWidget(self.segmentation_list_dock_widget, self.line_list_dock_widget)

        ##########################
        # Rect List Manager
        self.rect_list_manager = RectListManager(self.vtk_viewer, "Rects")
        toolbar, dock = self.rect_list_manager.setup_ui()
        if toolbar is not None:
            self.addToolBar(Qt.TopToolBarArea, toolbar)
        if dock is not None:
            self.addDockWidget(Qt.RightDockWidgetArea, dock)

        self.add_exclusive_actions(self.rect_list_manager.get_exclusive_actions())
        self.rect_list_manager.log_message.connect(self.handle_log_message) # Connect log messages to a handler
        self.managers.append(self.rect_list_manager)
        self.rect_list_dock_widget = dock
        self._prepare_manager_dock(self.rect_list_manager, dock)
        self.add_manager_visibility_toggle_menu(self.rect_list_manager, True)

        self.tabifyDockWidget(self.segmentation_list_dock_widget, self.rect_list_dock_widget)

        ##########################
        # nnUNet client manager
        from nnunet_client_manager import nnUNetDatasetManager
        self.nnunet_client_manager = nnUNetDatasetManager(self.segmentation_list_manager, "nnUNet Dashboard")
        toolbar, dock = self.nnunet_client_manager.setup_ui()
        if toolbar is not None:
            self.addToolBar(Qt.TopToolBarArea, toolbar)
        if dock is not None:
            self.addDockWidget(Qt.LeftDockWidgetArea, dock)

        self.add_exclusive_actions(self.nnunet_client_manager.get_exclusive_actions())
        self.nnunet_client_manager.log_message.connect(self.handle_log_message) # Connect log messages to a handler
        self.nnunet_client_manager.image_dataset_downloaded.connect(self.nnunet_image_dataset_downloaded)
        self.nnunet_client_manager.label_dataset_downloaded.connect(self.nnunet_label_dataset_downloaded)
        self.managers.append(self.nnunet_client_manager)
        self.nnunet_client_manager_widget = dock
        self._prepare_manager_dock(self.nnunet_client_manager, dock)
        self.add_manager_visibility_toggle_menu(self.nnunet_client_manager, True)

        #self.tabifyDockWidget(self.nnunet_client_manager, self.rect_list_dock_widget)

        # Add status bar
        self.status_bar = self.statusBar()
        self.status_bar.showMessage("Ready")  # Initial message

        self._apply_action_icons()
        self._restore_session_preferences()

        logger.info("MainWindow initialized")

        # Load a sample DICOM file
        #dicom_file = "./data/jaw_cal.dcm"
        #self.load_dicom(dicom_file)



    def _apply_action_icons(self):
        from ui_icons import apply_icon

        def walk(menu):
            for action in menu.actions():
                apply_icon(action)
                child = action.menu()
                if child is not None:
                    walk(child)

        walk(self.menuBar())
        for toolbar in self.findChildren(QToolBar):
            for action in toolbar.actions():
                apply_icon(action)

    def _prepare_manager_dock(self, manager, dock):
        if dock is None:
            return
        dock.setObjectName(dock_object_name(manager.name))
        dock.setAttribute(Qt.WA_DeleteOnClose, False)
        if not getattr(dock, "_hide_on_close_configured", False):
            dock._hide_on_close_configured = True
            dock.installEventFilter(self)

    def _manager_visibility_key(self, dock):
        return f"ui/manager_visible/{dock.objectName()}"

    def add_manager_visibility_toggle_menu(self, manager, visible):
        dock = manager.dock_widget
        toggle_action = QAction(manager.name, self)
        toggle_action.setCheckable(True)
        toggle_action.setChecked(bool(visible))
        toggle_action.setToolTip(f"Show or hide {manager.name}")
        self._manager_dock_open[id(dock)] = bool(visible)
        toggle_action.triggered.connect(
            lambda checked, m=manager: self._on_manager_toggle_triggered(m.dock_widget, checked)
        )
        if visible:
            dock.show()
        else:
            dock.hide()
        # Tab changes and shutdown also emit visibilityChanged. Those must not
        # overwrite the View menu choice; only the menu and the close button do.
        self._manager_visibility_actions.append((toggle_action, dock))
        self.managers_menu.addAction(toggle_action)

    def show_manager(self, manager):
        """Show a manager dock that is closed or covered by another tab."""
        dock = getattr(manager, "dock_widget", None)
        if dock is None or dock.isVisible():
            return
        self._on_manager_toggle_triggered(dock, True)

    def _on_manager_toggle_triggered(self, dock, checked):
        self._manager_dock_open[id(dock)] = bool(checked)
        self.toggle_dock_widget(dock, checked)
        if checked:
            dock.raise_()
        if not self._restoring_ui:
            self._save_manager_visibility()

    def _refresh_manager_visibility_checks(self):
        for action, dock in self._manager_visibility_actions:
            if action is None or dock is None:
                continue
            open_state = self._manager_dock_open.get(id(dock), not dock.isHidden())
            action.blockSignals(True)
            action.setChecked(bool(open_state))
            action.blockSignals(False)

    def eventFilter(self, obj, event):
        if isinstance(obj, QDockWidget) and event.type() == QEvent.Close:
            if getattr(self, "_closing", False):
                event.ignore()
                return True
            obj.hide()
            self._manager_dock_open[id(obj)] = False
            for action, dock in self._manager_visibility_actions:
                if dock is obj:
                    action.blockSignals(True)
                    action.setChecked(False)
                    action.blockSignals(False)
                    break
            if not self._restoring_ui:
                self._save_manager_visibility()
            event.ignore()
            return True
        return super().eventFilter(obj, event)

    def _save_manager_visibility(self):
        if self._restoring_ui or not self._accept_ui_saves:
            return
        for action, dock in self._manager_visibility_actions:
            if dock is None:
                continue
            visible = self._manager_dock_open.get(id(dock), not dock.isHidden())
            settings.setValue(self._manager_visibility_key(dock), bool(visible))
        settings.sync()

    def _apply_saved_manager_visibility(self):
        for action, dock in self._manager_visibility_actions:
            if dock is None:
                continue
            key = self._manager_visibility_key(dock)
            if not settings.contains(key):
                self._manager_dock_open[id(dock)] = not dock.isHidden()
                continue
            visible = as_bool(settings.value(key), True)
            self._manager_dock_open[id(dock)] = visible
            action.blockSignals(True)
            action.setChecked(visible)
            action.blockSignals(False)
            # show() on an already-open tab changes which tab is current.
            if visible == dock.isHidden():
                self.toggle_dock_widget(dock, visible)

    def _save_ui_layout(self):
        if self._restoring_ui or not self._accept_ui_saves:
            return
        settings.setValue("mainwindow/geometry", self.saveGeometry())
        settings.setValue("mainwindow/windowState", self.saveState())
        settings.setValue("mainwindow/maximized", self.isMaximized())
        settings.setValue("mainwindow/width", self.width())
        settings.setValue("mainwindow/height", self.height())
        self._save_manager_visibility()
        action = getattr(self, "toggle_image_action", None)
        if action is not None:
            settings.setValue("ui/base_image_visible", action.isChecked())
        slider = getattr(self.segmentation_list_manager, "brush_size_slider", None)
        if slider is not None:
            settings.setValue("ui/brush_size", int(slider.value()))
        url_input = getattr(self.nnunet_client_manager, "server_url_input", None)
        if url_input is not None:
            url = url_input.currentText().strip() if hasattr(url_input, "currentText") else url_input.text().strip()
            settings.setValue("ui/nnunet_server_url", url)
        settings.sync()

    def _restore_session_preferences(self):
        self._restoring_ui = True
        try:
            geometry = _settings_bytes(settings.value("mainwindow/geometry"))
            if geometry is not None:
                self.restoreGeometry(geometry)
            else:
                width = settings.value("mainwindow/width")
                height = settings.value("mainwindow/height")
                try:
                    if width is not None and height is not None:
                        self.resize(int(float(width)), int(float(height)))
                except (TypeError, ValueError):
                    pass
            state = _settings_bytes(settings.value("mainwindow/windowState"))
            if state is not None:
                self.restoreState(state)
            self._pending_maximized = as_bool(settings.value("mainwindow/maximized"), False)
            self._apply_saved_manager_visibility()
            self._refresh_manager_visibility_checks()

            if settings.contains("ui/base_image_visible") and getattr(self, "toggle_image_action", None) is not None:
                self.toggle_image_action.blockSignals(True)
                self.toggle_image_action.setChecked(as_bool(settings.value("ui/base_image_visible"), True))
                self.toggle_image_action.blockSignals(False)

            slider = getattr(self.segmentation_list_manager, "brush_size_slider", None)
            if slider is not None and settings.contains("ui/brush_size"):
                try:
                    slider.setValue(int(float(settings.value("ui/brush_size"))))
                except (TypeError, ValueError):
                    pass
                slider.slider.valueChanged.connect(lambda _value: self._save_ui_layout())

            url_input = getattr(self.nnunet_client_manager, "server_url_input", None)
            if url_input is not None:
                saved_url = settings.value("ui/nnunet_server_url")
                if saved_url:
                    self._select_nnunet_server_url(str(saved_url))
                if hasattr(url_input, "activated"):
                    url_input.activated.connect(lambda _index: self._save_ui_layout())
                elif hasattr(url_input, "editingFinished"):
                    url_input.editingFinished.connect(self._save_ui_layout)
        finally:
            self._restoring_ui = False

    def showEvent(self, event):
        super().showEvent(event)
        if self._first_show_done:
            return
        self._first_show_done = True
        # show() turns hidden docks back on. Re-apply after that settles,
        # and do not write those transient visibility events to settings.
        QTimer.singleShot(0, self._finish_ui_restore)

    def _finish_ui_restore(self):
        self._restoring_ui = True
        try:
            if self._pending_maximized and not self.isMaximized():
                self.showMaximized()
            self._apply_saved_manager_visibility()
            self._refresh_manager_visibility_checks()
        finally:
            self._restoring_ui = False
            self._accept_ui_saves = True

    def _on_base_image_toggled(self, checked):
        self.vtk_viewer.toggle_base_image(checked)
        if not self._restoring_ui:
            settings.setValue("ui/base_image_visible", bool(checked))
            settings.sync()

    def _current_window_level(self):
        return self.range_slider.get_width(), self.range_slider.get_center()

    def _remember_window_level(self, level, width):
        path = getattr(self, "image_path", None)
        if not path or width <= 0 or self._restoring_ui:
            return
        settings.setValue(window_level_settings_key(path), format_window_level(level, width))
        settings.sync()

    def _remembered_window_level(self, path):
        if not path:
            return None
        return parse_window_level(settings.value(window_level_settings_key(path)))

    def _apply_base_image_visibility(self):
        action = getattr(self, "toggle_image_action", None)
        actor = getattr(self.vtk_viewer, "image_actor", None)
        if action is None or actor is None:
            return
        actor.SetVisibility(action.isChecked())

    def _world_points(self, representation):
        first = representation.GetPoint1WorldPosition()
        second = representation.GetPoint2WorldPosition()
        return (
            [float(first[0]), float(first[1]), float(first[2])],
            [float(second[0]), float(second[1]), float(second[2])],
        )

    def _activate_profile_line(self, line):
        self._profile_target = ("line", id(line))
        self._refresh_open_profile()

    def _activate_profile_ruler(self, ruler):
        self._profile_target = ("ruler", id(ruler))
        self._refresh_open_profile()

    def _line_by_id(self, line_id):
        for name, line in self.line_list_manager.lines.items():
            if id(line) == line_id:
                return name, line
        return None

    def _ruler_by_id(self, ruler_id):
        for index, ruler in enumerate(self.vtk_viewer.rulers):
            if id(ruler) == ruler_id:
                return index, ruler
        return None

    def _current_profile_geometry(self):
        target = getattr(self, "_profile_target", None)
        if target and target[0] == "line":
            found = self._line_by_id(target[1])
            if found is not None:
                name, line = found
                p1, p2 = self._world_points(line.representation)
                return name, p1, p2
        if target and target[0] == "ruler":
            found = self._ruler_by_id(target[1])
            if found is not None:
                index, ruler = found
                p1, p2 = self._world_points(ruler.representation)
                return f"Ruler {index + 1}", p1, p2
        name = getattr(self.line_list_manager, "active_line_name", None)
        line = self.line_list_manager.lines.get(name) if name else None
        if line is not None:
            p1, p2 = self._world_points(line.representation)
            return name, p1, p2
        if self.vtk_viewer.rulers:
            ruler = self.vtk_viewer.rulers[-1]
            p1, p2 = self._world_points(ruler.representation)
            return f"Ruler {len(self.vtk_viewer.rulers)}", p1, p2
        return None

    def _refresh_open_profile(self):
        dialog = getattr(self, "_line_profile_dialog", None)
        if dialog is None or not dialog.isVisible():
            return
        from PyQt5.QtCore import QTimer
        timer = getattr(self, "_profile_refresh_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._push_profile)
            self._profile_refresh_timer = timer
        timer.start(30)

    def _push_profile(self):
        dialog = getattr(self, "_line_profile_dialog", None)
        if dialog is None or not dialog.isVisible():
            return
        if self.vtk_image is None:
            dialog.show_message("Open an image first.")
            return
        geometry = self._current_profile_geometry()
        if geometry is None:
            dialog.show_message("Add a ruler or select a line.")
            return
        from line_profile import sample_vtk_image
        label, p1, p2 = geometry
        distances, values = sample_vtk_image(self.vtk_image, p1, p2)
        dialog.show_profile(label, distances, values)

    def show_line_profile(self):
        if self.vtk_image is None:
            self.show_popup("Line Profile", "Open an image first.")
            return
        self._profile_target = None
        from line_profile import LineProfileDialog
        dialog = getattr(self, "_line_profile_dialog", None)
        if dialog is None:
            dialog = LineProfileDialog(self)
            self._line_profile_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        self._push_profile()

    def closeEvent(self, event):
        """
        Override the closeEvent to log application or window close.
        """
        if not self.ensure_changes_saved():
            event.ignore()
            return
        logger.info("MainWindow is closing.")
        self._closing = True
        self._restoring_ui = False
        self._accept_ui_saves = True
        self._save_ui_layout()
        # Hiding the window reports every dock as closed. Do not record that.
        self._accept_ui_saves = False
        super().closeEvent(event)

       

        

    def handle_log_message(self, log_type, message):
        """
        Handle log messages emitted by SegmentationListManager.
        """
        if log_type == "INFO":
            self.status_bar.showMessage(message)
            logger.info(message)  # Log the message
        elif log_type == "WARNING":
            self.status_bar.showMessage(f"WARNING: {message}")
            logger.warning(message)  # Log the warning
            self.show_popup("Warning", message, QMessageBox.Warning)
        elif log_type == "ERROR":
            self.status_bar.showMessage(f"ERROR: {message}")
            logger.error(message)  # Log the error
            self.show_popup("Error", message, QMessageBox.Critical)
        else:
            logger.debug(f"{log_type}: {message}")
            self.status_bar.showMessage(f"{log_type}: {message}")

    def show_popup(self, title, message, icon=None):
        """
        Display a QMessageBox with the specified title, message, and icon.
        """
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(title)
        msg_box.setText(message)

        if icon is None:
            icon = QMessageBox.Information
            
        msg_box.setIcon(icon)
        
        msg_box.exec_()

    def on_exclusiave_action_clicked(self):
        
        sender = self.sender()

        # Check if the sender is a QAction and retrieve its text
        if isinstance(sender, QAction):
            print(f"Exclusive action clicked: {sender.text()}")
        else:
            print("The sender is not a QAction.")

        # Get the QAction that triggered this signal
        sender = self.sender()

        # uncheck all other actions
        for action in self.exclusive_actions:
            if action is not sender:
                action.setChecked(False)

    def add_exclusive_actions(self, actions):
        for action in actions:
            self.exclusive_actions.append(action)
            action.triggered.connect(self.on_exclusiave_action_clicked)

    def print_status(self, msg):
        self.status_bar.showMessage(msg)

    def create_menu(self):
        # Create a menu bar
        menubar = self.menuBar()

        # Add the File menu
        file_menu = menubar.addMenu("File")
        self.create_file_menu(file_menu)

        # Add View menu
        view_menu = menubar.addMenu("View")
        self.create_view_menu(view_menu)

    def create_file_menu(self, file_menu):
        
        from PyQt5.QtWidgets import QAction
        
        # Add Open Image action
        open_image_action = QAction("Import Image", self)
        open_image_action.triggered.connect(self.import_image_clicked)
        file_menu.addAction(open_image_action)

        # Add Save Workspace action
        open_workspace_action = QAction("Open Workspace", self)
        open_workspace_action.triggered.connect(self.open_workspace)
        file_menu.addAction(open_workspace_action)

        # Add Save Workspace action
        save_workspace_action = QAction("Save Workspace", self)
        save_workspace_action.triggered.connect(self.save_workspace)
        file_menu.addAction(save_workspace_action)

        # Add Open Image action
        close_image_action = QAction("Close Workspace", self)
        close_image_action.triggered.connect(self.close_workspace)
        file_menu.addAction(close_image_action)

        # Print Object Properties Button
        print_objects_action = QAction("Print Object Properties", self)
        print_objects_action.triggered.connect(self.vtk_viewer.print_properties)
        file_menu.addAction(print_objects_action)
        
    def create_managers_menu(self, view_menu):
        self.managers_menu = view_menu.addMenu("Managers")
        self.managers_menu.aboutToShow.connect(self._refresh_manager_visibility_checks)

    def create_view_menu(self, view_menu):
        
        # Zoom In
        zoom_in_action = QAction("Zoom In", self)
        zoom_in_action.triggered.connect(self.vtk_viewer.zooming.zoom_in)
        view_menu.addAction(zoom_in_action)

        # Zoom Out
        zoom_out_action = QAction("Zoom Out", self)
        zoom_out_action.triggered.connect(self.vtk_viewer.zooming.zoom_out)
        view_menu.addAction(zoom_out_action)

        # Zoom Reset
        zoom_reset_action = QAction("Zoom Reset", self)
        zoom_reset_action.triggered.connect(self.vtk_viewer.zooming.zoom_reset)
        view_menu.addAction(zoom_reset_action)
        
        self.create_managers_menu(view_menu)

        # Add Toggle Button
        toggle_image_button = QAction("Toggle Base Image", self)
        toggle_image_button.setCheckable(True)
        toggle_image_button.setChecked(True)
        toggle_image_button.triggered.connect(self._on_base_image_toggled)
        view_menu.addAction(toggle_image_button)
        self.toggle_image_action = toggle_image_button


    def create_file_toolbar(self):
        # Create a toolbar
        toolbar = QToolBar("File Toolbar", self)
        toolbar.setObjectName("FileToolbar")
        self.addToolBar(Qt.TopToolBarArea, toolbar)

        # Add actions to the toolbar
        # Add Open DICOM action
        open_image_action = QAction("Import Image", self)
        open_image_action.triggered.connect(self.import_image_clicked)
        toolbar.addAction(open_image_action)

        # Add Save Workspace action
        open_workspace_action = QAction("Open Workspace", self)
        open_workspace_action.triggered.connect(self.open_workspace)
        toolbar.addAction(open_workspace_action)

        save_workspace_action = QAction("Save Workspace", self)
        save_workspace_action.triggered.connect(self.save_workspace)
        toolbar.addAction(save_workspace_action)

        close_image_action = QAction("Close Workspace", self)
        close_image_action.triggered.connect(self.close_workspace)
        toolbar.addAction(close_image_action)

    def create_view_toolbar(self):
        from labeled_slider import LabeledSlider
        from rangeslider import RangeSlider

        # Create a toolbar
        toolbar = QToolBar("View Toolbar", self)
        toolbar.setObjectName("ViewToolbar")
        self.addToolBar(Qt.TopToolBarArea, toolbar)

        # Add a label for context
        toolbar.addWidget(QLabel("Window/Level:", self))

        # Replace two QSliders with a RangeSlider for window and level
        self.range_slider = RangeSlider(self)
        self.range_slider.setFixedWidth(200)  # Adjust size for the toolbar
        self.range_slider.rangeChanged.connect(self.update_window_level)
        toolbar.addWidget(self.range_slider)
        
        # zoom in action
        zoom_in_action = QAction("Zoom In", self)
        zoom_in_action.triggered.connect(self.vtk_viewer.zooming.zoom_in)
        toolbar.addAction(zoom_in_action)    
        
         # zoom out action
        zoom_out_action = QAction("Zoom Out", self)
        zoom_out_action.triggered.connect(self.vtk_viewer.zooming.zoom_out)
        toolbar.addAction(zoom_out_action)    

        # zoom reset button
        zoom_reset_action = QAction("Zoom Reset", self)
        zoom_reset_action.triggered.connect(self.vtk_viewer.zooming.zoom_reset)
        toolbar.addAction(zoom_reset_action)        

        # zoom toggle button
        zoom_action = QAction("Zoom", self)
        zoom_action.setCheckable(True)
        zoom_action.toggled.connect(self.vtk_viewer.toggle_zooming_mode)
        toolbar.addAction(zoom_action)        

        # pan toggle button
        pan_action = QAction("Pan", self)
        pan_action.setCheckable(True)
        pan_action.toggled.connect(self.vtk_viewer.toggle_panning_mode)
        toolbar.addAction(pan_action)        

        # rotate plus 90 deg (x-->y)
        rot_plus_90_action = QAction("Rot +90", self)
        rot_plus_90_action.triggered.connect(self.rotate_plus_90_clicked)
        toolbar.addAction(rot_plus_90_action)        

        # rotate minus 90 deg (y-->x)
        rot_minus_90_action = QAction("Rot -90", self)
        rot_minus_90_action.triggered.connect(self.rotate_minus_90_clicked)
        toolbar.addAction(rot_minus_90_action)        

        # flip x
        flip_x_action = QAction("Flip X", self)
        flip_x_action.triggered.connect(self.flip_x_clicked)
        toolbar.addAction(flip_x_action)      

        # flip y
        flip_y_action = QAction("Flip Y", self)
        flip_y_action.triggered.connect(self.flip_y_clicked)
        toolbar.addAction(flip_y_action)      

        # pad is an exclusive
        self.add_exclusive_actions([pan_action])
        
        # Add ruler toggle action
        add_ruler_action = QAction("Add Ruler", self)
        add_ruler_action.triggered.connect(self.vtk_viewer.add_ruler)
        toolbar.addAction(add_ruler_action)

        profile_action = QAction("Line Profile", self)
        profile_action.triggered.connect(self.show_line_profile)
        toolbar.addAction(profile_action)

    def rotate_plus_90_clicked(self):
        
        if self.vtk_image is None:
            self.show_popup("Error", "Open an image first.")
            return 

        # Get image properties
        # dims = self.vtk_image.GetDimensions()
        # spacing = self.vtk_image.GetSpacing()
        # original_origin = self.vtk_image.GetOrigin()
        # direction = self.vtk_image.GetDirectionMatrix()
        # print('dims: ', dims)
        # print('spacing: ', spacing)
        # print('original_origin: ', original_origin)
        # print('direction: ', direction)

        # to itk image
        from itkvtk import vtk_to_sitk, sitk_to_vtk
        sitk_image = vtk_to_sitk(self.vtk_image)

        # rot 90
        from itk import rot90
        sitk_image_rotated = rot90(sitk_image, plus=True)

        # back to vtk image
        self.vtk_image = sitk_to_vtk(sitk_image_rotated)

       # Get image properties
        # dims = self.vtk_image.GetDimensions()
        # spacing = self.vtk_image.GetSpacing()
        # original_origin = self.vtk_image.GetOrigin()
        # direction = self.vtk_image.GetDirectionMatrix()
        # print('dims: ', dims)
        # print('spacing: ', spacing)
        # print('original_origin: ', original_origin)
        # print('direction: ', direction)

        # set image
        self.vtk_viewer.set_vtk_image(self.vtk_image, *self._current_window_level())
        
        self.vtk_viewer.render()

    def rotate_minus_90_clicked(self):
        
        if self.vtk_image is None:
            self.show_popup("Error", "Open an image first.")
            return 

        # to itk image
        from itkvtk import vtk_to_sitk, sitk_to_vtk
        sitk_image = vtk_to_sitk(self.vtk_image)

        # rot 90
        from itk import rot90
        sitk_image_rotated = rot90(sitk_image, plus=False)

        # back to vtk image
        self.vtk_image = sitk_to_vtk(sitk_image_rotated)

        # set image
        self.vtk_viewer.set_vtk_image(self.vtk_image, *self._current_window_level())
        
        self.vtk_viewer.render()

    def flip_x_clicked(self):
        
        if self.vtk_image is None:
            self.show_popup("Error", "Open an image first.")
            return 

        # to itk image
        from itkvtk import vtk_to_sitk, sitk_to_vtk
        sitk_image = vtk_to_sitk(self.vtk_image)

        # rot 90
        from itk import flip_x
        sitk_image_flipped = flip_x(sitk_image)

        # back to vtk image
        self.vtk_image = sitk_to_vtk(sitk_image_flipped)

        # set image
        self.vtk_viewer.set_vtk_image(self.vtk_image, *self._current_window_level())
        
        self.vtk_viewer.render()


    def flip_y_clicked(self):
        
        if self.vtk_image is None:
            self.show_popup("Error", "Open an image first.")
            return 

        # to itk image
        from itkvtk import vtk_to_sitk, sitk_to_vtk
        sitk_image = vtk_to_sitk(self.vtk_image)

        # rot 90
        from itk import flip_y
        sitk_image_flipped = flip_y(sitk_image)

        # back to vtk image
        self.vtk_image = sitk_to_vtk(sitk_image_flipped)

        # set image
        self.vtk_viewer.set_vtk_image(self.vtk_image, *self._current_window_level())
        
        self.vtk_viewer.render()



    def update_window_level(self):
        if self.vtk_image is not None:
            # Update the window and level using the RangeSlider values
            window = self.range_slider.get_width()
            level = self.range_slider.get_center()

            self.vtk_viewer.window_level_filter.SetWindow(window)
            self.vtk_viewer.window_level_filter.SetLevel(level)
            self.vtk_viewer.get_render_window().Render()

            self.print_status(f"Window: {window}, Level: {level}")
            self._remember_window_level(level, window)

    def get_list_dir(self):
        if settings.contains('last_directory'):
            return settings.value('last_directory')
        else:
            return '.'

    def import_image_clicked(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Open DICOM File", self.get_list_dir(), "Medical Image Files (*.dcm *.mhd *.mha);;DICOM Files (*.dcm);;MetaImage Files (*.mhd *.mha);;All Files (*)")
        
        if file_path == '':
            return 
        
        # save to last_directory
        settings.setValue("last_directory", os.path.dirname(file_path))
        self.load_image_file(file_path)

    def load_image_file(self, file_path):
        settings.setValue("last_directory", os.path.dirname(file_path))
        try:
            logger.info(f"Loading image from {file_path}")
            self.image_path = file_path 

            _,file_extension = os.path.splitext(file_path)
            file_extension = file_extension.lower()

            print(f"File extension: {file_extension}")  # Output: .mha      

            image_type = ""
            from itkvtk import load_vtk_image_using_sitk
            if file_extension == ".dcm" or is_dicom(file_path):
                # NOTE: this did not work for RTImage reading. So, using sitk to read images.
                #reader = vtk.vtkDICOMImageReader()
                self.vtk_image = load_vtk_image_using_sitk(file_path)
                image_type = "dicom"
            elif file_extension == ".mhd" or file_extension == ".mha":
                self.vtk_image = load_vtk_image_using_sitk(file_path)
                image_type = "meta"
            else:
                raise Exception("Only dicom or meta image formats are supported at the moment.")

            # Extract correct spacing for RTImage using pydicom
            if image_type == "dicom":
                
                import pydicom
                dicom_dataset = pydicom.dcmread(file_path)
                if hasattr(dicom_dataset, "Modality") and dicom_dataset.Modality == "RTIMAGE":

                    # Extract necessary tags
                    if hasattr(dicom_dataset, "ImagePlanePixelSpacing"):
                        pixel_spacing = dicom_dataset.ImagePlanePixelSpacing  # [row spacing, column spacing]
                    else:
                        raise ValueError("RTImage is missing ImagePlanePixelSpacing")

                    if hasattr(dicom_dataset, "RadiationMachineSAD"):
                        SAD = float(dicom_dataset.RadiationMachineSAD)
                    else:
                        raise ValueError("RTImage is missing RadiationMachineSAD")

                    if hasattr(dicom_dataset, "RTImageSID"):
                        SID = float(dicom_dataset.RTImageSID)
                    else:
                        raise ValueError("RTImage is missing RTImageSID")

                    # Scale pixel spacing to SAD scale
                    scaling_factor = SAD / SID
                    scaled_spacing = [spacing * scaling_factor for spacing in pixel_spacing]

                    # Update spacing in vtkImageData
                    self.vtk_image.SetSpacing(scaled_spacing[1], scaled_spacing[0], 1.0)  # Column, Row, Depth

                    # Print the updated spacing
                    print(f"Updated Spacing: {self.vtk_image.GetSpacing()}")
            
            self.image_type = image_type

            # align the center of the image to the center of the world coordiante system
            # Get image properties
            dims = self.vtk_image.GetDimensions()
            spacing = self.vtk_image.GetSpacing()
            original_origin = self.vtk_image.GetOrigin()

            print('dims: ', dims)
            print('spacing: ', spacing)
            print('original_origin: ', original_origin)

            # Get the scalar range (pixel intensity range)
            scalar_range = self.vtk_image.GetScalarRange()

            self.range_slider.range_min = scalar_range[0]
            self.range_slider.range_max = scalar_range[1]
            self.range_slider.low_value = scalar_range[0]
            self.range_slider.high_value = scalar_range[1]
            self.range_slider.update()  
            
            self.vtk_viewer.set_vtk_image(self.vtk_image, *self._current_window_level())


            self.setWindowTitle(f"Image Labeler 2D - {os.path.basename(file_path)}")
            
            logger.info("Image loaded successfully")
            self.segmentation_list_manager.update_nnunet_prediction_tool_button_state()
            return True
        except Exception as e:
            logger.error(f"Failed to load image:{e}") 
            self.show_popup("Load Image", f"Error: Load Image Failed, {str(e)}", QMessageBox.Critical)
            return False


    def modified(self):
        for manager in self.managers:
            if manager.modified():
                return True
        return False
    
    def show_yes_no_question_dialog(self, title, msg):
        # Create a message box
        msg_box = QMessageBox(self)
        msg_box.setIcon(QMessageBox.Question)  # Set the icon to a question mark
        msg_box.setWindowTitle(title)  # Set the title of the dialog
        msg_box.setText(msg)  # Set the main message
        msg_box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)  # Add Yes and No buttons
        
        # Set the default button to Yes
        msg_box.setDefaultButton(QMessageBox.Yes)
        
        # Show the dialog and get the user's response
        response = msg_box.exec_()
        
        if response == QMessageBox.Yes:
            return True
        elif response == QMessageBox.No:
            return False

    def show_yes_no_cancel_question_dialog(self, title, msg):
        """Return 'yes', 'no', or 'cancel'."""
        msg_box = QMessageBox(self)
        msg_box.setIcon(QMessageBox.Question)
        msg_box.setWindowTitle(title)
        msg_box.setText(msg)
        msg_box.setStandardButtons(QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
        msg_box.setDefaultButton(QMessageBox.Yes)
        response = msg_box.exec_()
        if response == QMessageBox.Yes:
            return "yes"
        if response == QMessageBox.No:
            return "no"
        return "cancel"

    def ensure_changes_saved(self):
        """Ask to save dirty work. Return False when the user cancels."""
        if not self.modified():
            return True
        choice = self.show_yes_no_cancel_question_dialog(
            "Save Workspace",
            "There are unsaved changes. Do you want to save the workspace?",
        )
        if choice == "cancel":
            return False
        if choice == "no":
            return True
        return bool(self.save_workspace())
            
    def get_nnunet_prediction_context(self):
        """Server and dataset used by the nnUNet Prediction Tool."""
        manager = self.nnunet_client_manager
        dataset = manager.get_selected_dataset() or {}
        return {
            "server_url": manager.get_server_url(),
            "case": {},
            "dataset": dataset,
        }

    def close_workspace(self):

        if self.vtk_image is None:
            self.show_popup("Close Image", "No image has been loaded.")
            return False

        if not self.ensure_changes_saved():
            return False
        
        for manager in self.managers:
            manager.clear()

        self.vtk_viewer.clear()

        self.image_path = None
        self.vtk_image = None
        self.image_type = None
        self.segmentation_list_manager.update_nnunet_prediction_tool_button_state()
        return True

    def reset_modified(self):
        for manager in self.managers:
            manager.reset_modified()

    def _select_nnunet_server_url(self, url):
        from config import set_nnunet_selected_server_url
        url = str(url or "").strip().rstrip("/")
        if not url:
            return
        widget = getattr(self.nnunet_client_manager, "server_url_input", None)
        if widget is None:
            return
        set_nnunet_selected_server_url(url)
        if hasattr(widget, "findText"):
            index = widget.findText(url)
            if index < 0:
                widget.addItem(url)
                index = widget.findText(url)
            if index >= 0:
                widget.setCurrentIndex(index)
        elif hasattr(widget, "setText"):
            widget.setText(url)

    def _copy_image_geometry(self, source, target):
        if source is None or target is None:
            return
        target.SetOrigin(source.GetOrigin())
        target.SetSpacing(source.GetSpacing())
        if hasattr(target, "SetDirectionMatrix") and hasattr(source, "GetDirectionMatrix"):
            target.SetDirectionMatrix(source.GetDirectionMatrix())

    def _load_nnunet_label_layers(self, labels_path):
        dataset = self.nnunet_client_manager.get_selected_dataset() or {}
        labels = dataset.get("labels") or {}
        composit = None
        if labels_path and os.path.exists(labels_path):
            from itkvtk import extract_binary_label_image, load_vtk_image_using_sitk
            composit = load_vtk_image_using_sitk(labels_path)
            self._copy_image_geometry(self.vtk_image, composit)

        manager = self.segmentation_list_manager
        for label_name, label_value in labels.items():
            try:
                value = int(label_value)
            except (TypeError, ValueError):
                continue
            if value <= 0:
                continue
            if composit is not None:
                label_image = extract_binary_label_image(composit, value)
                self._copy_image_geometry(self.vtk_image, label_image)
            else:
                label_image = manager.create_empty_segmentation()
            color = manager.color_rotator.next()
            manager.add_layer(
                segmentation=label_image,
                layer_name=str(label_name),
                color_vtk=[color[0] / 255.0, color[1] / 255.0, color[2] / 255.0],
                alpha=0.4,
            )

    def _apply_nnunet_window_level(self, window_level):
        if not isinstance(window_level, dict):
            return
        try:
            window = float(window_level.get("window"))
            level = float(window_level.get("level"))
        except (TypeError, ValueError):
            return
        if window <= 0:
            return
        low = level - window / 2.0
        high = level + window / 2.0
        slider = self.range_slider
        slider.range_min = min(slider.range_min, low)
        slider.range_max = max(slider.range_max, high)
        slider.low_value = low
        slider.high_value = high
        slider.update()
        self.update_window_level()

    def nnunet_image_dataset_downloaded(self, image_path, labels_path, sender):
        import qt_tools
        if sender is not None:
            sender._load_completed = False
        if self.vtk_image is not None and not self.close_workspace():
            return
        with qt_tools.busy_progress(self, title="Loading", label="Opening image in viewer..."):
            if not self.load_image_file(image_path):
                return
            self._load_nnunet_label_layers(labels_path)
            self._apply_nnunet_window_level(getattr(sender, "_pending_load_window_level", None))
            self.reset_modified()
        if sender is not None:
            sender._load_completed = True

    def nnunet_label_dataset_downloaded(self, labels_path, sender):
        import qt_tools
        if self.modified() and not self.ensure_changes_saved():
            return
        if self.vtk_image is None:
            self.show_popup(
                "Load Label",
                "Open the image before downloading its label.",
                QMessageBox.Warning,
            )
            return
        if not labels_path or not os.path.exists(labels_path):
            self.show_popup(
                "Load Label",
                f"Label file not found: {labels_path}",
                QMessageBox.Warning,
            )
            return
        with qt_tools.busy_progress(self, title="Loading Label", label="Applying label layers..."):
            self.segmentation_list_manager.clear()
            self._load_nnunet_label_layers(labels_path)
            self.reset_modified()



    def save_workspace(self):
        import json
        import os
        from PyQt5.QtWidgets import QFileDialog

        """Save the current workspace to a folder."""
        if self.vtk_image is None:
            self.print_status("No image loaded. Cannot save workspace.")
            return False

        # workspace json file
        workspace_json_path, _ = QFileDialog.getSaveFileName(self, "Save Workspace", "", "Json (*.json)")
        if not workspace_json_path:
            logger.info("Save workspace operation canceled by user.")
            return False 
        
        # save to last_directory
        settings.setValue("last_directory", os.path.dirname(workspace_json_path))

        try:
            # data folder for the workspace
            data_dir = workspace_json_path+".data"
            if not os.path.exists(data_dir):
                os.makedirs(data_dir)
                logger.debug(f"Created data directory: {data_dir}")

            # Create a metadata dictionary
            workspace_data = {
                "window_settings": {
                    "level": self.range_slider.get_center(),
                    "width": self.range_slider.get_width(),
                    "range_min" : self.range_slider.range_min,
                    "range_max" : self.range_slider.range_max
                }
            }

            # Save input image as '.mha'
            from itkvtk import save_vtk_image_using_sitk
            input_image_path = os.path.join(data_dir, "input_image.mhd")
            save_vtk_image_using_sitk(self.vtk_image, input_image_path)
            logger.info(f"Saved input image to {input_image_path}")
            
            logger.info('Saving manager states')
            for manager in self.managers:
                logger.info(f'{manager} - Saving state')
                manager.save_state(workspace_data, data_dir)

            # Save metadata as 'workspace.json'
            with open(workspace_json_path, "w") as f:
                json.dump(workspace_data, f, indent=4)
            
            # clear the modifed flags of managers
            for manager in self.managers:
                manager.reset_modified()
            
            logger.info(f"Workspace metadata saved to {workspace_json_path}.")
            self.print_status(f"Workspace saved to {workspace_json_path}.")
            self.show_popup("Save Workspace", "Workspace saved successfully.", QMessageBox.Information)
            return True
        except Exception as e:
            logger.error(f"Failed to save workspace: {e}", exc_info=True)
            self.print_status("Failed to save workspace. Check logs for details.")
            self.show_popup("Save Workspace", f"Error saving workspace: {str(e)}", QMessageBox.Critical)
            return False      

    def open_workspace(self):
        """Load a workspace from a folder."""
        workspace_json_path, _ = QFileDialog.getOpenFileName(self, "Select Workspace File", self.get_list_dir(), "JSON Files (*.json)")
        if not workspace_json_path:
           logger.info("Load workspace operation canceled by user.")
           return

        # save to last dir
        settings.setValue('last_directory', os.path.dirname(workspace_json_path))
        self.open_workspace_file(workspace_json_path)

    def open_workspace_file(self, workspace_json_path):
        """Open a saved workspace or a project JSON from another application."""
        import json
        import os

        if not workspace_json_path:
            return
        try:
            with open(workspace_json_path, "r") as handle:
                workspace_data = json.load(handle)
        except Exception as exc:
            logger.error(f"Failed to read workspace: {exc}", exc_info=True)
            self.print_status("Failed to load workspace. Check logs for details.")
            self.show_popup(
                "Open Workspace",
                f"Could not read project file:\n{workspace_json_path}\n\n{exc}",
                QMessageBox.Critical,
            )
            return

        image_path = project_image_path(workspace_json_path, workspace_data)
        if image_path is not None:
            if not image_path or not os.path.isfile(image_path):
                message = f"Image file not found:\n{image_path or workspace_json_path}"
                logger.error(message)
                self.print_status(message)
                self.show_popup("Open Workspace", message, QMessageBox.Critical)
                return
            if self.load_image_file(image_path):
                self._apply_project_window(workspace_data)
            return

        data_path = workspace_json_path+".data"
        if not os.path.exists(data_path):
            msg = "Workspace data folder not found."
            logger.error(msg)
            self.print_status(msg)
            return

        try:
            logger.info(f"Loaded workspace metadata from {workspace_json_path}.")

            # Clear existing workspace
            self.vtk_image = None
            #self.point_list_manager.points.clear()

            from itkvtk import load_vtk_image_using_sitk

            # Load input image
            input_image_path = os.path.join(data_path, "input_image.mhd")
            if os.path.exists(input_image_path):
                self.vtk_image = load_vtk_image_using_sitk(input_image_path)
                logger.info(f"Loaded input image from {input_image_path}.")
            else:
                raise FileNotFoundError(f"Input image file not found at {input_image_path}")

            # Restore window settings
            window_settings = workspace_data.get("window_settings", {})
            window = window_settings.get("width", 1)
            level = window_settings.get("level", 0)

            # Get the scalar range (pixel intensity range)
            scalar_range = self.vtk_image.GetScalarRange()

            self.range_slider.range_min = scalar_range[0]
            self.range_slider.range_max = scalar_range[1]
            self.range_slider.low_value = level-window/2
            self.range_slider.high_value = level+window/2
            self.range_slider.update()  

            self.vtk_viewer.set_vtk_image(self.vtk_image, window, level)

            logger.info('loading manager states')
            for manager in self.managers:
                logger.info(f'{manager} - Loading state')
                manager.load_state(workspace_data, data_path, {'base_image': self.vtk_image})

            # clear the modifed flags of managers
            for manager in self.managers:
                manager.reset_modified()

            self.print_status(f"Workspace loaded from {data_path}.")
            logger.info("Loaded workspace successfully.")

        except Exception as e:
            logger.error(f"Failed to load workspace: {e}", exc_info=True)
            self.print_status("Failed to load workspace. Check logs for details.")

    def _apply_project_window(self, workspace_data):
        window_settings = workspace_data.get("window_settings") or {}
        if "level" not in window_settings or "width" not in window_settings:
            return
        if self.vtk_image is None:
            return
        try:
            level = float(window_settings["level"])
            width = float(window_settings["width"])
        except (TypeError, ValueError):
            return
        self.range_slider.low_value = level - width / 2
        self.range_slider.high_value = level + width / 2
        self.range_slider.update()
        self.vtk_viewer.set_vtk_image(self.vtk_image, width, level)
  
    def toggle_dock_widget(self, dock_widget, checked):
        # Toggle the visibility of the dock widget based on the checked state
        if checked:
            dock_widget.show()
        else:
            dock_widget.hide()



        


def _strip_project_args(argv):
    kept = [argv[0]] if argv else []
    skip_next = False
    for arg in argv[1:]:
        if skip_next:
            skip_next = False
            continue
        if arg in ("--project", "--open", "-p"):
            skip_next = True
            continue
        if arg.startswith("--project=") or arg.startswith("--open="):
            continue
        if (not arg.startswith("-")) and arg.lower().endswith(".json"):
            continue
        kept.append(arg)
    return kept


def main():
    if _smoke_requested():
        _run_smoke_test()
    logger.info("Application started")
    open_json = resolve_cli_project_path(sys.argv)
    sys.argv = _strip_project_args(sys.argv)

    from PyQt5.QtCore import QTimer
    from app_icon import load_app_icon
    from splash_screen import close_splash, create_splash, show_message
    from ui_theme import apply_material_theme
    from version import __version__

    app = QApplication(sys.argv)
    if not open_json:
        open_json = resolve_cli_project_path(list(app.arguments()))

    apply_material_theme(app)
    app_icon = load_app_icon(_resource_dir())
    app.setWindowIcon(app_icon)
    app.aboutToQuit.connect(lambda: logger.info("Application is quitting."))

    splash = create_splash(version=__version__, icon=app_icon)
    splash.show()
    show_message(splash, "Loading modules...")
    show_message(splash, "Building main window...")
    main_window = MainWindow()
    main_window.setWindowIcon(app_icon)

    show_message(splash, "Ready")
    main_window.show()
    QApplication.processEvents()
    close_splash(splash)
    main_window.raise_()
    main_window.activateWindow()
    if open_json:
        logger.info(f"CLI project: {open_json}")

        def _open_cli_project(path=open_json):
            main_window.open_workspace_file(path)

        # After splash + first paint. Frozen Windows apps often miss
        # singleShot(0) while the splash is still processing events.
        QTimer.singleShot(250, _open_cli_project)
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
