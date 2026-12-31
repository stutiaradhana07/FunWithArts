from django.contrib import admin
from .models import Payment, Refund


from .models import SettlementIssue


@admin.register(SettlementIssue)
class IssueAdmin(admin.ModelAdmin):
    list_display = ('reference', 'problem', 'created_at', 'resolved')
    list_filter = ('resolved', 'problem')
    readonly_fields = ('reference', 'problem', 'created_at')


class LedgerAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class RefundInline(admin.TabularInline):
    model = Refund
    extra = 0
    readonly_fields = ('razorpay_refund_id', 'amount', 'status', 'created_at', 'processed_at')


@admin.register(Payment)
class PaymentAdmin(LedgerAdmin):
    list_display = (
        'id', 
        'order', 
        'razorpay_order_id', 
        'razorpay_payment_id',
        'amount', 
        'status', 
        'payment_method',
        'created_at'
    )
    list_filter = ('status', 'payment_method', 'created_at')
    search_fields = (
        'order__id', 
        'razorpay_order_id', 
        'razorpay_payment_id',
        'order__contact_email'
    )
    readonly_fields = (
        'razorpay_order_id', 
        'razorpay_payment_id', 
        'razorpay_signature',
        'created_at', 
        'updated_at', 
        'captured_at'
    )
    inlines = [RefundInline]
    
    def get_readonly_fields(self, request, obj=None):
        readonly = list(self.readonly_fields)
        if obj and obj.status != Payment.PaymentStatus.PENDING:
            readonly.extend(['amount', 'currency', 'order'])
        return readonly


@admin.register(Refund)
class RefundAdmin(LedgerAdmin):
    list_display = (
        'id', 
        'payment', 
        'razorpay_refund_id', 
        'amount', 
        'status', 
        'created_at'
    )
    list_filter = ('status', 'created_at')
    search_fields = (
        'payment__order__id', 
        'razorpay_refund_id',
        'payment__razorpay_payment_id'
    )
    readonly_fields = (
        'razorpay_refund_id',
        'payment',
        'amount',
        'created_at',
        'processed_at'
    )
    
    def get_readonly_fields(self, request, obj=None):
        readonly = list(self.readonly_fields)
        if obj and obj.status != Refund.RefundStatus.PENDING:
            readonly.extend(['reason'])
        return readonly
