from django.db import transaction
from django.utils.html import format_html
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from .models import EmailDeliveryTracking, EmailRetryQueue


class ContactLimit(SimpleRateThrottle):
    scope = 'studio_enquiry'
    rate = '5/hour'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class Enquiry(serializers.Serializer):
    key = serializers.UUIDField()
    first_name = serializers.CharField(max_length=80)
    last_name = serializers.CharField(max_length=80)
    email = serializers.EmailField(max_length=254)
    message = serializers.CharField(max_length=4000)


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([ContactLimit])
@transaction.atomic
def contact(request):
    form = Enquiry(data=request.data)
    form.is_valid(raise_exception=True)
    data = form.validated_data
    body = "{first_name} {last_name}\nReply to: {email}\n\n{message}".format(**data)
    tracking, created = EmailDeliveryTracking.objects.get_or_create(
        enquiry_key=data['key'], defaults=dict(
            recipient_email='notifications@funwithartstudio.com',
            subject='Studio enquiry', body_plain=body, body_html=str(format_html('<pre>{}</pre>', body)),
            status=EmailDeliveryTracking.EmailStatus.RETRY))
    if created:
        EmailRetryQueue.objects.create(tracking=tracking, scheduled_at=timezone.now())
    elif tracking.body_plain != body:
        return Response({'detail': 'Please submit the updated message again.'}, status=409)
    return Response({'accepted': True}, status=202)
