/**
 * Canonicalizacao da AST em fluxo de tokens estruturais.
 *
 * O objetivo e apagar o que varia sem mudar a estrutura (nomes, tipos e
 * literais) e preservar o que define a forma do codigo (palavras-chave,
 * operadores, fluxo de controle, estrutura JSX e chamadas de metodo). Duas
 * funcoes com a mesma logica sobre DTOs diferentes produzem o mesmo fluxo.
 */
import type * as TS from "typescript";
import type { TypeScriptApi } from "./compiler.ts";

/** Substituto de qualquer identificador. */
export const VAR_TOKEN = "$VAR";
/** Substituto de qualquer anotacao de tipo nomeada. */
export const TYPE_TOKEN = "$TYPE";
/** Substituto de qualquer valor literal. */
export const LIT_TOKEN = "$LIT";

export interface NormalizedShape {
  /** Fluxo canonico de tokens, em pre-ordem. */
  readonly tokens: readonly string[];
  /** Nos visitados pela normalizacao (a raiz conta como 1). */
  readonly nodeCount: number;
}

export interface Normalizer {
  normalize(node: TS.Node): NormalizedShape;
}

/**
 * Monta um normalizador amarrado a uma instancia da Compiler API, com os
 * conjuntos de `SyntaxKind` pre-calculados uma unica vez.
 */
export function createNormalizer(api: TypeScriptApi): Normalizer {
  const kind = api.SyntaxKind;

  // Tipos nomeados colapsam em $TYPE e nao sao percorridos: e isso que faz
  // duas rotinas identicas sobre interfaces diferentes casarem em 100%.
  const typeShapeKinds = new Set<TS.SyntaxKind>([kind.TypeReference, kind.PropertySignature]);

  const identifierKinds = new Set<TS.SyntaxKind>([kind.Identifier, kind.PrivateIdentifier]);

  const literalKinds = new Set<TS.SyntaxKind>([
    kind.StringLiteral,
    kind.NumericLiteral,
    kind.BigIntLiteral,
    kind.NoSubstitutionTemplateLiteral,
    kind.RegularExpressionLiteral,
    kind.TrueKeyword,
    kind.FalseKeyword,
    kind.NullKeyword,
  ]);

  function kindName(value: TS.SyntaxKind): string {
    return kind[value] ?? `Kind${String(value)}`;
  }

  function normalize(root: TS.Node): NormalizedShape {
    const tokens: string[] = [];
    let nodeCount = 0;

    // Pilha explicita em vez de recursao: expressao longa encadeada gera AST
    // profunda e estourava a pilha do interpretador.
    const stack: TS.Node[] = [root];
    const children: TS.Node[] = [];

    while (stack.length > 0) {
      const node = stack.pop();
      if (node === undefined) {
        break;
      }
      nodeCount += 1;

      if (typeShapeKinds.has(node.kind)) {
        tokens.push(TYPE_TOKEN);
        continue;
      }
      if (identifierKinds.has(node.kind)) {
        tokens.push(VAR_TOKEN);
        continue;
      }
      if (literalKinds.has(node.kind)) {
        tokens.push(LIT_TOKEN);
        continue;
      }

      tokens.push(kindName(node.kind));

      // O operador faz parte da estrutura: sem ele, `a + b` e `a === b`
      // ficariam indistinguiveis.
      if (api.isBinaryExpression(node)) {
        tokens.push(kindName(node.operatorToken.kind));
      } else if (api.isPrefixUnaryExpression(node) || api.isPostfixUnaryExpression(node)) {
        tokens.push(kindName(node.operator));
      }

      children.length = 0;
      api.forEachChild(node, (child) => {
        children.push(child);
      });
      for (let index = children.length - 1; index >= 0; index -= 1) {
        const child = children[index];
        if (child !== undefined) {
          stack.push(child);
        }
      }
    }

    return { tokens, nodeCount };
  }

  return { normalize };
}
