"""
/api/crm/sso/      → abre el CRM con el usuario de VozipCX (navegación, no fetch)
/api/crm/lookup/   → ficha del cliente en el CRM para la consola del agente
/api/crm/status/   → ¿está activo el CRM?
"""
from urllib.parse import quote

from django.conf import settings
from django.http import HttpResponseRedirect
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import crm


class CrmSsoView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        nxt = request.query_params.get('next') or '/crm'
        if not crm.enabled() or not getattr(settings, 'CRM_SSO_SECRET', ''):
            return Response({'detail': 'El CRM no está activado (deploy.sh --with-crm).'}, status=404)
        if not request.user.is_authenticated:
            back = '/api/crm/sso/?next=' + quote(nxt, safe='')
            return HttpResponseRedirect('/login?redirect=' + quote(back, safe=''))
        token = crm.sso_token(request.user, nxt)
        return HttpResponseRedirect('/crm/vozipcx/sso?token=' + quote(token, safe=''))


class CrmLookupView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(crm.lookup(phone=(request.query_params.get('phone') or '').strip(),
                                   contact_id=request.query_params.get('contact_id') or None))


class CrmStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({'enabled': crm.enabled()})
