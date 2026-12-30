from django.db import models

from django.conf import settings


class SavedAddress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    label = models.CharField(max_length=60)
    full = models.CharField(max_length=255)
    city = models.CharField(max_length=120)
    state = models.CharField(max_length=120)
    pincode = models.CharField(max_length=6)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ['-is_default', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['user'], condition=models.Q(is_default=True),
                                    name='one_default_address_per_user'),
        ]
