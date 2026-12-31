from django.views.decorators.cache import never_cache
from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import SavedAddress


class AddressSerializer(serializers.ModelSerializer):
    pincode = serializers.RegexField(r'^[1-9][0-9]{5}$')

    class Meta:
        model = SavedAddress
        fields = ['id', 'label', 'full', 'city', 'state', 'pincode', 'is_default']


@never_cache
@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def addresses(request):
    if request.method == 'GET':
        return Response(AddressSerializer(SavedAddress.objects.filter(user=request.user), many=True).data)
    return change_address(request)


@never_cache
@api_view(['PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def address_detail(request, pk):
    return change_address(request, pk)


@transaction.atomic
def change_address(request, pk=None):
    get_user_model().objects.select_for_update().get(pk=request.user.pk)
    book = SavedAddress.objects.filter(user=request.user)
    address = get_object_or_404(book, pk=pk) if pk is not None else None
    if request.method == 'DELETE':
        address.delete()
        if address.is_default:
            replacement = book.first()
            if replacement:
                replacement.is_default = True
                replacement.save(update_fields=['is_default'])
        return Response(status=204)

    serializer = AddressSerializer(address, data=request.data, partial=address is not None)
    serializer.is_valid(raise_exception=True)
    default = not book.exists() or bool(address and address.is_default) or serializer.validated_data.get('is_default', False)
    if default:
        book.filter(is_default=True).update(is_default=False)
    serializer.save(user=request.user, is_default=default)
    return Response(serializer.data, status=200 if address else 201)
