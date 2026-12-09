import vtk

def to_vtk_color(c):
    return [c[0]/255, c[1]/255, c[2]/255]

def from_vtk_color(c):
    return [int(c[0]*255), int(c[1]*255), int(c[2]*255)]

def copy_image_origin_spacing_direction_matrix(source, target):
    """Copy geometry from source vtkImageData onto target."""
    if source is None or target is None:
        return
    target.SetOrigin(source.GetOrigin())
    target.SetSpacing(source.GetSpacing())
    if hasattr(target, "SetDirectionMatrix") and hasattr(source, "GetDirectionMatrix"):
        target.SetDirectionMatrix(source.GetDirectionMatrix())


def create_uchar_image_based_on_image(base_image, fill_pixel_value=0):
    """Unsigned-char image with the same geometry as base_image, filled with one value."""
    if base_image is None:
        raise ValueError("Base image data is not loaded. Cannot create segmentation.")

    uchar_image = vtk.vtkImageData()
    uchar_image.SetDimensions(base_image.GetDimensions())
    copy_image_origin_spacing_direction_matrix(base_image, uchar_image)
    uchar_image.AllocateScalars(vtk.VTK_UNSIGNED_CHAR, 1)
    uchar_image.GetPointData().GetScalars().Fill(fill_pixel_value)
    return uchar_image


def remove_widget(widget, renderer):
    if widget:
        # Disable the widget
        widget.EnabledOff()

        # If the widget has a representation, remove associated actors
        if hasattr(widget, "GetRepresentation"):
            representation = widget.GetRepresentation()
            if hasattr(representation, "GetActors"):
                actors = vtk.vtkActorCollection()
                representation.GetActors(actors)
                actors.InitTraversal()
                for i in range(actors.GetNumberOfItems()):
                    renderer.RemoveActor(actors.GetNextActor())

        # Remove the widget from the interactor (if any)
        interactor = widget.GetInteractor()
        if interactor and hasattr(widget, "interaction_observer_id"):
            interactor.RemoveObserver(widget.interaction_observer_id)
            widget.interaction_observer_id = None

        # Free memory by deleting the widget
        del widget
        widget = None

        # Trigger re-rendering of the scene
        renderer.GetRenderWindow().Render()

# Display orientation -------------------------------------------------------
# Image row 0 (DICOM top row; the gantry / head side of a head-first supine AP
# image) is shown at the top of the view, like a DICOM viewer. World (image)
# coordinates are unchanged: the camera's model transform mirrors y for
# display only, so pickers still return image millimeters. The camera itself
# (focal point, position) lives in the mirrored "view" space; use the helpers
# below to move between the two.
ROW_ZERO_ON_TOP = True


def apply_display_orientation(camera, row_zero_on_top=ROW_ZERO_ON_TOP):
    transform = vtk.vtkTransform()
    transform.Scale(1.0, -1.0 if row_zero_on_top else 1.0, 1.0)
    camera.SetModelTransformMatrix(transform.GetMatrix())


def _apply_matrix(matrix, values, w):
    out = matrix.MultiplyPoint((float(values[0]), float(values[1]), float(values[2]), w))
    return [out[0], out[1], out[2]]


def view_to_world_point(camera, point):
    """A camera-space point (e.g. the focal point) in image world coordinates."""
    inverse = vtk.vtkMatrix4x4()
    vtk.vtkMatrix4x4.Invert(camera.GetModelTransformMatrix(), inverse)
    return _apply_matrix(inverse, point, 1.0)


def world_to_view_vector(camera, vector):
    """A world (image) displacement expressed in camera space."""
    return _apply_matrix(camera.GetModelTransformMatrix(), vector, 0.0)


def view_center_world(renderer):
    """The image world point at the center of the view."""
    return view_to_world_point(renderer.GetActiveCamera(), renderer.GetActiveCamera().GetFocalPoint())
