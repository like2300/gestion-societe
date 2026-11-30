"""Renvoie le lien d'activation des offres gratuites en attente.

Usage : python manage.py renvoyer_liens_activation_gratuits
        python manage.py renvoyer_liens_activation_gratuits --societe spark

Un seul e-mail part par demande. Le destinataire est le créateur de la société.
Sans danger à relancer : chaque envoi crée un nouveau lien valable 1 heure.
"""

from django.core.management.base import BaseCommand

from gestion import abonnements
from gestion.models import AbonnementSociete


class Command(BaseCommand):
    help = "Renvoie le lien d'activation par e-mail à chaque demandeur d'une offre gratuite en attente."

    def add_arguments(self, parser):
        parser.add_argument(
            "--societe",
            help="Nom exact de la société à traiter.",
        )

    def handle(self, *args, **options):
        demandes = AbonnementSociete.objects.filter(
            statut="EN_ATTENTE",
            forfait__prix=0,
        ).select_related("societe", "societe__createur", "forfait")

        nom = options.get("societe")
        if nom:
            demandes = demandes.filter(societe__nom=nom)

        envoyes = 0
        sans_destinataire = 0
        for abonnement in demandes:
            if abonnements.notifier_activation_gratuite(abonnement):
                envoyes += 1
            else:
                sans_destinataire += 1

        if envoyes == 0 and sans_destinataire == 0:
            self.stdout.write("Aucune demande gratuite en attente.")
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"{envoyes} lien(s) envoyé(s), {sans_destinataire} sans destinataire."
            )
        )
