from rest_framework import permissions


class IsCreator(permissions.BasePermission):
    """Object-level: only the user who created the object may access it."""

    def has_object_permission(self, request, view, obj):
        return obj.created_by_id == request.user.id


class IsCreatorOrReadOnly(permissions.BasePermission):
    """Object-level: anyone authenticated may read; only the creator may modify."""

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        return obj.created_by_id == request.user.id
