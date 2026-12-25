<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE TS>
<TS version="2.1" language="fr_FR">
<context>
    <name>Processing</name>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Download LiDAR and derived products data</source>
        <translation>Télécharger les données LiDAR et produits dérivés</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>
Downloads the French IGN LiDAR HD tiles (1 km x 1 km) that intersect your Area of Interest (AOI).

&lt;b&gt;Data types&lt;/b&gt;
- MNT: Digital Terrain Model (bare earth elevation)
- MNS: Digital Surface Model (surface with vegetation/buildings)
- MNH: Digital Height Model (object heights above terrain)
- LIDAR: classified point cloud (COPC LAZ)

&lt;b&gt;Resolution&lt;/b&gt;
- MNT, MNS and MNH: 0.50 m per pixel (native). At 1 m and 2 m, each pixel averages the native ones.
- LIDAR: always the full point cloud, at least 10 pulses/m² (5 above 3200 m of altitude).
- Guadeloupe: only available at 0.50 m.

&lt;b&gt;Multiple tiles&lt;/b&gt;
- Download All: keep the tiles as they are
- Merge All: combine them into a single file
- Most Coverage: only the tile that covers most of the AOI

Copyright © 2025-2026 Samy KHELIL
License: GNU General Public License v2.0 or later
Repository: https://github.com/sameeeyy/PointCloudFR
</source>
        <translation>
Télécharge les tuiles LiDAR HD de l'IGN (1 km x 1 km) qui intersectent votre zone d'intérêt (AOI).

&lt;b&gt;Types de données&lt;/b&gt;
- MNT : Modèle Numérique de Terrain (altitude du sol nu)
- MNS : Modèle Numérique de Surface (surface avec végétation et bâtiments)
- MNH : Modèle Numérique de Hauteur (hauteur des objets au-dessus du sol)
- LIDAR : nuage de points classé (COPC LAZ)

&lt;b&gt;Résolution&lt;/b&gt;
- MNT, MNS et MNH : 0,50 m par pixel (natif). À 1 m et 2 m, chaque pixel est la moyenne des pixels natifs.
- LIDAR : toujours le nuage de points complet, au moins 10 impulsions/m² (5 au-dessus de 3200 m d'altitude).
- Guadeloupe : disponible uniquement à 0,50 m.

&lt;b&gt;Tuiles multiples&lt;/b&gt;
- Télécharger tout : garder les tuiles telles quelles
- Fusionner : les combiner en un seul fichier
- Plus grande surface : uniquement la tuile qui couvre le mieux la zone

Copyright © 2025-2026 Samy KHELIL
Licence : GNU General Public License v2.0 ou ultérieure
Dépôt : https://github.com/sameeeyy/PointCloudFR
</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Input AOI layer</source>
        <translation>Couche de zone d'intérêt (AOI)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Data type to download</source>
        <translation>Type de données à télécharger</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Output folder</source>
        <translation>Dossier de sortie</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Maximum concurrent downloads</source>
        <translation>Téléchargements simultanés maximum</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Strategy for multiple tiles</source>
        <translation>Stratégie de traitement des tuiles multiples</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Load data after download</source>
        <translation>Charger les données après le téléchargement</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Force download (ignore existing files)</source>
        <translation>Forcer le téléchargement (ignorer les fichiers existants)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Verify SSL certificates (untick behind an SSL-inspecting proxy)</source>
        <translation>Vérifier les certificats SSL (à décocher derrière un proxy qui inspecte le SSL)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Download directory</source>
        <translation>Répertoire de téléchargement</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Data file</source>
        <translation>Fichier de données</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Data files for iteration (semicolon separated)</source>
        <translation>Fichiers de données pour itération (séparés par des points-virgules)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>MNT (Digital Terrain Model)</source>
        <translation>MNT (Modèle Numérique de Terrain)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>MNS (Digital Surface Model)</source>
        <translation>MNS (Modèle Numérique de Surface)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>MNH (Digital Height Model)</source>
        <translation>MNH (Modèle Numérique de Hauteur)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>LIDAR (Point Cloud, at least 10 pulses/m²)</source>
        <translation>LIDAR (nuage de points, au moins 10 impulsions/m²)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Download All (No Merge)</source>
        <translation>Télécharger tout (sans fusion)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Merge All Intersecting</source>
        <translation>Fusionner les tuiles qui intersectent</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Use Most Coverage</source>
        <translation>Utiliser la tuile qui couvre la plus grande surface de la zone (AOI)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>Resolution</source>
        <translation>Résolution</translation>
    </message>
    <message>
        <location filename="../resolution_widget.py" line="0"/>
        <source>Full point cloud (single version)</source>
        <translation>Nuage de points complet (version unique)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>0.50 m (native)</source>
        <translation>0,50 m (natif)</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>1 m</source>
        <translation>1 m</translation>
    </message>
    <message>
        <location filename="../lidar_algorithm.py" line="0"/>
        <source>2 m</source>
        <translation>2 m</translation>
    </message>
</context>
<context>
    <name>LidarPlugin</name>
    <message>
        <location filename="../__init__.py" line="0"/>
        <source>Welcome to PointCloudFR!</source>
        <translation>Bienvenue dans PointCloudFR !</translation>
    </message>
    <message>
        <location filename="../__init__.py" line="0"/>
        <source>You can find the tools in the Processing Toolbox under 'PointCloudFR'.</source>
        <translation>Les outils sont disponibles dans la boîte à outils de traitement sous 'PointCloudFR'.</translation>
    </message>
</context>
</TS>
