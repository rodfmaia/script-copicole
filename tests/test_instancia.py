import uuid

from launcher.instancia import Instancia


def test_segunda_instancia_chama_a_primeira():
    nome = f"teste-{uuid.uuid4().hex}"  # não se confunde com o programa de verdade
    primeira, segunda = Instancia(nome), Instancia(nome)
    assert primeira.e_a_primeira
    assert not segunda.e_a_primeira
    assert not primeira.foi_chamada()
    segunda.chamar_a_primeira()
    assert primeira.foi_chamada()
    assert not primeira.foi_chamada()  # cada chamada é ouvida uma vez só
