INSERT INTO notes (title, content, content_format)
SELECT demo.title, demo.content, 'plain'
FROM (
    VALUES
        (
            'Bienvenue dans AI Notes',
            'Cette note fictive présente l''application. Vous pouvez la modifier ou la supprimer librement.'
        ),
        (
            'Idées fictives pour une architecture Zero Trust',
            'Exemple synthétique : vérifier explicitement les accès, limiter les privilèges et journaliser les décisions.'
        ),
        (
            'Checklist de prise de notes',
            'Exemple fictif : définir le sujet, noter les idées importantes, puis rédiger un résumé clair.'
        )
) AS demo(title, content)
WHERE NOT EXISTS (SELECT 1 FROM notes);
